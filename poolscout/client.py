"""Offline fixture and bounded online JSON transports with the same route contract."""
import hashlib
import json
import math
import os
import re
import socket
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import config as cfg
from .domain import get, time_value

FIXTURES = Path(__file__).with_name("fixtures")
DEMO_TIME = datetime.fromisoformat(cfg.DEMO_AT)
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
RESPONSE_CHUNK_BYTES = 64 * 1024
MAX_JSON_DEPTH = 64
TRANSIENT_HTTP = frozenset({502, 503, 504})


def now():
    return datetime.now(timezone.utc)


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                         suffix=".tmp", delete=False) as f:
            name = f.name
            json.dump(value, f, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
            f.write("\n")
        os.replace(name, path)
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


@dataclass(frozen=True)
class Reply:
    payload: dict
    fetched_at: datetime


class DataError(Exception):
    """A safe-to-display provider failure; excludes response body and secrets."""


class BodyTimeout(TimeoutError):
    """The response body exceeded the elapsed read budget."""


def rpc_body(mint):
    return {"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
            "params": [mint, {"encoding": "jsonParsed", "commitment": "finalized"}]}


class DemoSource:
    mode = "demo"

    def __init__(self):
        self.files = {}

    def read(self, name):
        if name not in self.files:
            self.files[name] = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        return self.files[name]

    def cg(self, path, params=None):
        if path == cfg.NEW_POOLS:
            return Reply(self.read("new_pools"), DEMO_TIME)
        parts = path.removeprefix(cfg.NETWORK + "/").split("/")
        if parts[0] == "tokens" and len(parts) == 2:
            file = "token_data"
        elif parts[0] == "tokens" and len(parts) == 3:
            file = {"info": "token_info", "pools": "token_pools", "top_holders": "top_holders"}.get(parts[2])
        elif parts[0] == "pools" and len(parts) == 4 and parts[2:] == ["ohlcv", "day"]:
            file = "pool_ohlcv"
        else:
            file = None
        obj = self.read(file).get(parts[1]) if file else None
        if file == "pool_ohlcv" and get(obj, "meta", "requested_mint") != get(params, "token"):
            obj = None
        if obj is None:
            raise DataError("fixture coverage absent for this resource")
        return Reply(obj, DEMO_TIME)

    def rpc(self, mint):
        obj = self.read("rpc").get(mint)
        if obj is None:
            raise DataError("fixture RPC result absent")
        return Reply(obj, DEMO_TIME)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward an API key to a redirect target.


def https_base(raw, label):
    try:
        p = urlsplit(raw)
        if (p.scheme != "https" or not p.hostname or p.username is not None or p.password is not None
                or p.query or p.fragment or any(c.isspace() for c in raw)):
            raise ValueError
        _ = p.port
    except ValueError:
        raise DataError(f"{label} must be an HTTPS URL without credentials, query or fragment") from None
    return raw.rstrip("/")


def retry_after_seconds(raw):
    raw = (raw or "").strip()
    if re.fullmatch(r"[0-9]+", raw):
        significant = raw.lstrip("0")
        # Keep extremely long values out of integer parsing and delay calculations.
        return max(1, int(significant or "0")) if len(significant) <= 8 else 99_999_999
    try:
        stamp = parsedate_to_datetime(raw)
        return max(1, stamp.timestamp() - time.time()) if stamp.tzinfo else None
    except (ValueError, OverflowError, TypeError, OSError):
        return None


def transient_connection(error):
    reason = error.reason if isinstance(error, URLError) else error
    return (isinstance(reason, (TimeoutError, ConnectionError, IncompleteRead))
            or (isinstance(reason, socket.gaierror) and reason.errno == socket.EAI_AGAIN))


def nonfinite_json(_):
    raise ValueError("non-finite JSON value")


def finite_float(raw):
    value = float(raw)
    if not math.isfinite(value):
        nonfinite_json(raw)
    return value


def check_json_depth(value, remaining):
    if isinstance(value, dict):
        values = value.values()
    elif isinstance(value, list):
        values = value
    else:
        return
    if remaining == 0:
        raise ValueError("JSON nesting exceeds limit")
    for item in values:
        check_json_depth(item, remaining - 1)


def load_json(raw, max_depth=MAX_JSON_DEPTH):
    value = json.loads(raw, parse_constant=nonfinite_json, parse_float=finite_float)
    check_json_depth(value, max_depth)
    return value


def read_response(resp, label, timeout):
    length = getattr(resp, "length", None)  # urllib's HTTPResponse, before reading.
    expected = length if type(length) is int else None
    if expected is not None and expected > MAX_RESPONSE_BYTES:
        raise DataError(f"{label}: JSON response too large")
    deadline = time.monotonic() + timeout
    # HTTPResponse.read(amt) may wait for amt bytes even as the stream drips data.
    # Check the absolute budget around each read1, including at completion.
    read = getattr(resp, "read1", None) or resp.read
    body = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise BodyTimeout
        chunk = read(min(RESPONSE_CHUNK_BYTES, MAX_RESPONSE_BYTES + 1 - len(body)))
        if time.monotonic() >= deadline:
            raise BodyTimeout
        if not chunk:
            break
        body.extend(chunk)
        if len(body) > MAX_RESPONSE_BYTES:
            raise DataError(f"{label}: JSON response too large")
        if len(body) == expected:
            break
    if expected is not None and len(body) < expected:
        raise IncompleteRead(body, expected - len(body))
    return body


class LiveSource:
    mode = "live"

    def __init__(self, cache: Path):
        self.cache = cache / "http"
        self.base = https_base(os.environ.get("COINGECKO_API_BASE", cfg.PRO), "COINGECKO_API_BASE")
        self.rpc_url = https_base(os.environ.get("SOLANA_RPC_URL", cfg.RPC), "SOLANA_RPC_URL")
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        if self.key and not re.fullmatch(r"[!-~]+", self.key):
            raise DataError("COINGECKO_API_KEY contains invalid header characters")
        self.auth_header = ("x-cg-demo-api-key" if urlsplit(self.base).hostname == "api.coingecko.com"
                            else "x-cg-pro-api-key")
        self.opener = build_opener(NoRedirect())
        self.last_requests = {}
        self.cooldowns = {}
        self.unavailable = set()

    def cg(self, path, params=None):
        query = "?" + urlencode(sorted(params.items())) if params else ""
        cache_ttl = cfg.MARKET_TTL if path == cfg.NEW_POOLS else cfg.DETAIL_TTL
        header = {self.auth_header: self.key} if self.key else {}
        # Endpoint names are used in diagnostics. URLs and key values stay private.
        label = "CoinGecko " + ("token data" if len(path.split("/")) == 6 and "/tokens/" in path
                              else path.rsplit("/", 1)[-1])
        if label.endswith(" day"):
            label = "CoinGecko pool OHLCV"
        timeout = cfg.HTTP_TIMEOUT if path == cfg.NEW_POOLS else cfg.DETAIL_HTTP_TIMEOUT
        return self._fetch(self.base + path + query, label, header, cache_ttl, timeout)

    def rpc(self, mint):
        return self._fetch(self.rpc_url, "Solana RPC getAccountInfo", {}, cfg.RPC_TTL,
                           cfg.DETAIL_HTTP_TIMEOUT, rpc_body(mint))

    def _fetch(self, url, label, headers, ttl, timeout, body=None):
        raw_body = None if body is None else json.dumps(body).encode("utf-8")
        namespace = self.auth_header if headers else "anonymous"
        fingerprint = hashlib.sha256((namespace + "\n" + url).encode() + (raw_body or b""))
        cache = self.cache / (fingerprint.hexdigest() + ".json")
        try:
            entry = load_json(cache.read_text(encoding="utf-8"), MAX_JSON_DEPTH + 1)
            stamp = time_value(get(entry, "fetched_at"))
            payload = get(entry, "payload")
            if stamp and isinstance(payload, dict) and 0 <= (now() - stamp).total_seconds() <= ttl:
                return Reply(payload, stamp)
        except (OSError, ValueError, RecursionError):
            pass

        host = urlsplit(url).hostname
        host_id = hashlib.sha256(host.encode()).hexdigest()
        cooldown = self.cache / f"cooldown-{host_id}.json"
        hdr = {"Accept": "application/json", "User-Agent": "PoolScout/0.1", **headers}
        if body is not None:
            hdr["Content-Type"] = "application/json"
        req = Request(url, data=raw_body, headers=hdr)
        raw = self._request(req, host, cooldown, label, timeout)
        try:
            payload = load_json(raw)
        except (ValueError, RecursionError):
            raise DataError(f"{label}: invalid JSON response") from None
        if not isinstance(payload, dict):
            raise DataError(f"{label}: invalid JSON envelope")
        if body is None:
            if payload.get("status") or payload.get("errors") or not isinstance(payload.get("data"), (dict, list)):
                raise DataError(f"{label}: missing market data envelope")
        else:
            code = get(payload, "error", "code")
            if payload.get("error") is not None or not isinstance(payload.get("result"), dict):
                raise DataError(f"{label}: JSON-RPC error" + (f" ({code})" if type(code) is int else ""))
        stamp = now()
        try:
            atomic_json(cache, {"fetched_at": stamp.isoformat(), "payload": payload})
        except (OSError, ValueError, RecursionError):
            pass  # An unavailable cache must not suppress a valid live response.
        return Reply(payload, stamp)

    def _cooldown_state(self, host, path):
        local = self.cooldowns.get(host)
        try:
            entry = load_json(path.read_text(encoding="utf-8"))
            deadline = get(entry, "until")
            if type(deadline) in (float, int) and math.isfinite(deadline):
                # Files written by older versions stored only the 429 deadline.
                status = 503 if get(entry, "status") == 503 else 429
                if local is None or deadline > local[0]:
                    return deadline, status, False
        except (OSError, ValueError, OverflowError, RecursionError):
            pass
        return (*local, True) if local else (0, 429, False)

    def _check_cooldown(self, host, path, label):
        deadline, status, local = self._cooldown_state(host, path)
        remaining = math.ceil(deadline - time.time())
        if remaining > 0:
            prefix = f"skipped after HTTP {status}; " if local else f"HTTP {status} "
            raise DataError(f"{label}: {prefix}cooldown still active; retry in {remaining}s")

    def _record_cooldown(self, host, path, wait, status):
        deadline = time.time() + wait
        current, _, _ = self._cooldown_state(host, path)
        if deadline > current:
            self.cooldowns[host] = (deadline, status)
            with suppress(OSError):
                atomic_json(path, {"until": deadline, "status": status})

    def _request(self, req, host, cooldown, label, timeout):
        self._check_cooldown(host, cooldown, label)
        if host in self.unavailable:
            raise DataError(f"{label}: skipped after repeated transient failures; retry in a later run")
        wait = 0
        for attempt in range(2):
            elapsed = time.monotonic() - self.last_requests.get(host, float("-inf"))
            delay = max(wait, cfg.REQUEST_GAP - elapsed)
            if delay > 0:
                time.sleep(delay)
                self._check_cooldown(host, cooldown, label)
            self.last_requests[host] = time.monotonic()
            try:
                with self.opener.open(req, timeout=timeout) as resp:
                    return read_response(resp, label, timeout)
            except HTTPError as e:
                status = e.code
                hint = e.headers.get("Retry-After") if status in (429, 503) and e.headers else None
                with suppress(OSError, HTTPException):
                    e.close()
                retry = retry_after_seconds(hint) if hint else None
                message = f"{label}: HTTP {status}"
                if status == 429 or (status == 503 and retry is not None):
                    wait = retry if retry is not None else cfg.RATE_LIMIT_FALLBACK
                    self._record_cooldown(host, cooldown, wait, status)
                    suffix = (f" (Retry-After: {math.ceil(wait)}s)" if retry is not None
                              else f" (retry in {math.ceil(wait)}s)")
                    if attempt or wait > cfg.MAX_RETRY_WAIT:
                        if attempt:
                            self.unavailable.add(host)
                        raise DataError(message + suffix) from None
                    continue
                if status not in TRANSIENT_HTTP:
                    raise DataError(message) from None
            except (OSError, HTTPException) as e:
                retryable = transient_connection(e)
                detail = "connection or timeout error"
                if isinstance(e, BodyTimeout):
                    detail = "response body timed out"
                elif isinstance(e, IncompleteRead):
                    detail = "truncated HTTP response"
                elif isinstance(e, HTTPException) and not retryable:
                    detail = "invalid HTTP response"
                message = f"{label}: {detail}"
                if not retryable:
                    raise DataError(message) from None
            if attempt:
                # An unavailable provider should not cause a timeout for every optional lookup.
                self.unavailable.add(host)
                raise DataError(message) from None
            wait = cfg.RETRY_DELAY
