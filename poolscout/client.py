"""Offline fixture and bounded online JSON transports with the same route contract."""
import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import config as cfg
from .domain import get, time_value

FIXTURES = Path(__file__).with_name("fixtures")
DEMO_TIME = datetime.fromisoformat(cfg.DEMO_AT)
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


def now():
    return datetime.now(timezone.utc)


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                         suffix=".tmp", delete=False) as f:
            name = f.name
            json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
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


def cooldown_seconds(raw):
    if re.fullmatch(r"[0-9]{1,8}", raw):
        return max(1, int(raw))
    try:
        stamp = parsedate_to_datetime(raw)
        return max(1, stamp.timestamp() - time.time()) if stamp.tzinfo else 60
    except (ValueError, OverflowError, TypeError, OSError):
        return 60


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
        self.limited = set()

    def cg(self, path, params=None):
        query = "?" + urlencode(sorted(params.items())) if params else ""
        cache_ttl = cfg.MARKET_TTL if path == cfg.NEW_POOLS else cfg.DETAIL_TTL
        header = {self.auth_header: self.key} if self.key else {}
        # Endpoint names are used in diagnostics. URLs and key values stay private.
        label = "CoinGecko " + ("token data" if len(path.split("/")) == 6 and "/tokens/" in path
                              else path.rsplit("/", 1)[-1])
        if label.endswith(" day"):
            label = "CoinGecko pool OHLCV"
        return self._fetch(self.base + path + query, label, header, cache_ttl)

    def rpc(self, mint):
        return self._fetch(self.rpc_url, "Solana RPC getAccountInfo", {}, cfg.RPC_TTL, rpc_body(mint))

    def _fetch(self, url, label, headers, ttl, body=None):
        raw_body = None if body is None else json.dumps(body).encode("utf-8")
        namespace = self.auth_header if headers else "anonymous"
        fingerprint = hashlib.sha256((namespace + "\n" + url).encode() + (raw_body or b""))
        cache = self.cache / (fingerprint.hexdigest() + ".json")
        try:
            entry = json.loads(cache.read_text(encoding="utf-8"))
            stamp = time_value(get(entry, "fetched_at"))
            payload = get(entry, "payload")
            if stamp and isinstance(payload, dict) and 0 <= (now() - stamp).total_seconds() <= ttl:
                return Reply(payload, stamp)
        except (OSError, ValueError):
            pass

        host = urlsplit(url).hostname
        if host in self.limited:
            raise DataError(f"{label}: skipped after HTTP 429; retry in a later run")
        host_id = hashlib.sha256(host.encode()).hexdigest()
        cooldown = self.cache / f"cooldown-{host_id}.json"
        try:
            deadline = get(json.loads(cooldown.read_text(encoding="utf-8")), "until")
            if type(deadline) in (float, int) and time.time() < deadline:
                raise DataError(f"{label}: HTTP 429 cooldown still active")
        except (OSError, ValueError):
            pass
        time.sleep(max(0, self.last_requests.get(host, 0) + cfg.REQUEST_GAP - time.monotonic()))
        self.last_requests[host] = time.monotonic()
        hdr = {"Accept": "application/json", "User-Agent": "PoolScout/0.1", **headers}
        if body is not None:
            hdr["Content-Type"] = "application/json"
        req = Request(url, data=raw_body, headers=hdr)
        try:
            with self.opener.open(req, timeout=cfg.HTTP_TIMEOUT) as resp:
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise DataError(f"{label}: JSON response too large")
            payload = json.loads(raw)
        except HTTPError as e:
            status = e.code
            retry = e.headers.get("Retry-After", "")
            if status == 429:
                self.limited.add(host)
                try:
                    atomic_json(cooldown, {"until": time.time() + cooldown_seconds(retry)})
                except OSError:
                    pass
            e.close()
            suffix = f" (Retry-After: {retry}s)" if status == 429 and re.fullmatch(r"[0-9]{1,8}", retry) else ""
            raise DataError(f"{label}: HTTP {status}{suffix}") from None
        except (URLError, OSError):
            raise DataError(f"{label}: connection or timeout error") from None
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
        except (OSError, ValueError):
            pass  # An unavailable cache must not suppress a valid live response.
        return Reply(payload, stamp)
