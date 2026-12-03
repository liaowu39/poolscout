import json
import socket
import ssl
from datetime import datetime, timezone
from email.message import Message
from email.utils import formatdate
from http.client import BadStatusLine, HTTPResponse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from poolscout import client, config


class TransportResilienceTest(TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict("os.environ", {
            "COINGECKO_API_BASE": "https://api.coingecko.com/api/v3",
            "COINGECKO_API_KEY": "synthetic-secret",
            "SOLANA_RPC_URL": "https://rpc.invalid",
        }))
        self.monotonic = 100.0
        self.wall = client.DEMO_TIME.timestamp()
        self.enterContext(patch.object(client.time, "monotonic", side_effect=lambda: self.monotonic))
        self.enterContext(patch.object(client.time, "time", side_effect=lambda: self.wall))
        self.enterContext(patch.object(client, "now", side_effect=lambda: datetime.fromtimestamp(self.wall, timezone.utc)))
        self.sleep = self.enterContext(patch.object(client.time, "sleep", side_effect=self.advance))
        self.open = self.enterContext(patch.object(client, "build_opener")).return_value.open
        self.source = client.LiveSource(self.cache)

    def advance(self, seconds):
        self.wall += seconds
        self.monotonic += seconds

    def cooldown(self):
        path, = (self.cache / "http").glob("cooldown-*.json")
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def http_error(status, retry=None):
        headers = Message()
        if retry is not None:
            headers["Retry-After"] = retry
        return HTTPError("https://secret.invalid/?key=synthetic-secret", status, "synthetic-secret",
                         headers, BytesIO(b"synthetic-secret"))

    @staticmethod
    def market_response():
        return BytesIO(b'{"data": []}')

    @staticmethod
    def rpc_response():
        return BytesIO(b'{"result": {"value": null}}')

    def test_short_429_persists_before_retry_and_recovers(self):
        deadline = self.wall + 3
        error = self.http_error(429, "3")

        def during_sleep(seconds):
            self.assertEqual(self.cooldown(), {"until": deadline, "status": 429})
            with self.assertRaisesRegex(client.DataError, r"HTTP 429 cooldown still active; retry in 3s"):
                client.LiveSource(self.cache).cg(config.NEW_POOLS)
            self.advance(seconds)

        self.sleep.side_effect = during_sleep
        self.open.side_effect = [error, self.market_response()]
        self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": []})
        self.sleep.assert_called_once_with(3)
        self.assertEqual(self.open.call_count, 2)
        self.assertTrue(error.fp.closed)
        for call in self.open.call_args_list:
            self.assertEqual(call.kwargs["timeout"], config.HTTP_TIMEOUT)

    def test_repeated_short_429_uses_only_two_attempts_and_records_new_deadline(self):
        self.open.side_effect = [self.http_error(429, "1"), self.http_error(429, "4"), self.market_response()]
        with self.assertRaisesRegex(client.DataError, r"HTTP 429 \(Retry-After: 4s\)"):
            self.source.cg(config.NEW_POOLS)
        self.assertEqual(self.cooldown(), {"until": self.wall + 4, "status": 429})
        with self.assertRaisesRegex(client.DataError, r"skipped after HTTP 429; cooldown still active; retry in 4s"):
            self.source.cg(config.NEW_POOLS, {"page": 2})
        self.sleep.assert_called_once_with(config.REQUEST_GAP)
        self.assertEqual(self.open.call_count, 2)
        self.advance(4)
        with self.assertRaisesRegex(client.DataError, "skipped after repeated transient failures"):
            self.source.cg(config.NEW_POOLS, {"page": 2})
        self.assertEqual(client.LiveSource(self.cache).cg(config.NEW_POOLS).payload, {"data": []})
        self.assertEqual(self.open.call_count, 3)

    def test_429_without_usable_hint_records_fallback_without_sleeping(self):
        self.open.side_effect = self.http_error(429, "malformed synthetic-secret")
        with self.assertRaisesRegex(client.DataError, rf"HTTP 429 \(retry in {config.RATE_LIMIT_FALLBACK}s\)") as error:
            self.source.cg(config.NEW_POOLS)
        self.assertNotIn("synthetic-secret", str(error.exception))
        self.assertEqual(self.cooldown(), {"until": self.wall + config.RATE_LIMIT_FALLBACK, "status": 429})
        self.sleep.assert_not_called()
        self.open.assert_called_once()

    def test_503_long_retry_after_date_is_shared_and_expires_without_delay(self):
        deadline = self.wall + 80
        date = formatdate(deadline, usegmt=True)
        self.open.side_effect = [self.http_error(503, date), self.rpc_response(), self.market_response()]
        with self.assertRaisesRegex(client.DataError, r"HTTP 503 \(Retry-After: 80s\)"):
            self.source.cg(config.NEW_POOLS)
        self.assertEqual(self.cooldown(), {"until": deadline, "status": 503})
        self.advance(79.25)
        with self.assertRaisesRegex(client.DataError, r"HTTP 503 cooldown still active; retry in 1s"):
            client.LiveSource(self.cache).cg(config.NEW_POOLS)
        self.assertEqual(self.source.rpc("other-host").payload, {"result": {"value": None}})
        self.advance(0.75)
        self.assertEqual(client.LiveSource(self.cache).cg(config.NEW_POOLS).payload, {"data": []})
        self.assertEqual(self.open.call_count, 3)
        self.sleep.assert_not_called()

    def test_503_short_hint_is_honored(self):
        self.open.side_effect = [self.http_error(503, "4"), self.market_response()]
        self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": []})
        self.sleep.assert_called_once_with(4)
        self.assertEqual(self.open.call_count, 2)

    def test_502_503_and_504_without_hints_are_retried_once(self):
        for status in (502, 503, 504):
            with self.subTest(status=status):
                self.open.reset_mock()
                self.open.side_effect = [self.http_error(status), self.market_response()]
                self.sleep.reset_mock()
                source = client.LiveSource(self.cache)
                self.assertEqual(source.cg(config.NEW_POOLS, {"page": status}).payload, {"data": []})
                self.sleep.assert_called_once_with(config.REQUEST_GAP)
                self.assertEqual(self.open.call_count, 2)
        self.assertFalse(list(self.cache.rglob("cooldown-*.json")))

    def test_transient_network_failures_recover_with_pacing(self):
        errors = (TimeoutError("synthetic-secret"), URLError(ConnectionResetError("synthetic-secret")),
                  URLError(socket.gaierror(socket.EAI_AGAIN, "synthetic-secret")))
        for page, error in enumerate(errors, 1):
            with self.subTest(error=type(error).__name__):
                self.open.reset_mock()
                self.sleep.reset_mock()
                self.open.side_effect = [error, self.market_response()]
                source = client.LiveSource(self.cache)
                self.assertEqual(source.cg(config.NEW_POOLS, {"page": page}).payload, {"data": []})
                self.assertEqual(self.open.call_count, 2)
                self.sleep.assert_called_once_with(config.REQUEST_GAP)

    def test_exhausted_optional_timeouts_skip_host_but_keep_cache_and_rpc(self):
        class SlowBody(BytesIO):
            def read1(self, _):
                raise TimeoutError("synthetic-secret")

        self.open.side_effect = [self.market_response(), SlowBody(), TimeoutError("synthetic-secret"),
                                 self.rpc_response()]
        cached = self.source.cg(config.NEW_POOLS)
        with self.assertRaisesRegex(client.DataError, "connection or timeout error") as error:
            self.source.cg(f"{config.TOKENS}/test-mint/info")
        self.assertNotIn("synthetic-secret", str(error.exception))
        with self.assertRaisesRegex(client.DataError, "skipped after repeated transient failures"):
            self.source.cg(f"{config.TOKENS}/other-mint/info")
        self.assertEqual(self.source.cg(config.NEW_POOLS), cached)
        self.assertEqual(self.source.rpc("other-host").payload, {"result": {"value": None}})
        self.assertEqual(self.open.call_count, 4)
        self.assertEqual([call.kwargs["timeout"] for call in self.open.call_args_list],
                         [config.HTTP_TIMEOUT, *([config.DETAIL_HTTP_TIMEOUT] * 3)])
        self.assertEqual(self.sleep.call_count, 2)
        self.assertFalse(list(self.cache.rglob("cooldown-*.json")))

    def test_progressing_body_timeout_retries_and_rejects_late_responses(self):
        owner = self

        class DrippingBody(BytesIO):
            def __init__(self):
                super().__init__(b'{"data": []}')
                self.read_sizes = []

            def read(self, _):
                raise AssertionError("slow streams should be read with read1")

            def read1(self, size):
                self.read_sizes.append(size)
                owner.advance(1.25)
                return super().read1(min(1, size))

        path = f"{config.TOKENS}/test-mint/info"
        first, second = DrippingBody(), DrippingBody()
        self.open.side_effect = [first, second]
        before = self.monotonic
        with self.assertRaisesRegex(client.DataError, "response body timed out"):
            self.source.cg(path)
        self.assertEqual(self.open.call_count, 2)
        self.assertEqual(self.monotonic - before, 10 + config.RETRY_DELAY)
        self.assertEqual(first.read_sizes, [client.RESPONSE_CHUNK_BYTES] * 4)
        self.assertEqual(second.read_sizes, first.read_sizes)
        self.assertTrue(first.closed and second.closed)
        self.assertFalse(list(self.cache.rglob("*.json")))
        with self.assertRaisesRegex(client.DataError, "skipped after repeated transient failures"):
            self.source.cg(path)
        self.assertEqual(self.open.call_count, 2)

    def test_nontransient_http_and_tls_errors_fail_without_retries(self):
        self.open.side_effect = [self.http_error(403), URLError(ssl.SSLCertVerificationError("synthetic-secret")),
                                 BadStatusLine("synthetic-secret"), self.market_response()]
        for message in ("HTTP 403", "connection or timeout error", "invalid HTTP response"):
            with self.assertRaisesRegex(client.DataError, message) as error:
                self.source.cg(config.NEW_POOLS)
            self.assertNotIn("synthetic-secret", str(error.exception))
        self.assertEqual(self.open.call_count, 3)
        self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": []})

    def test_truncated_length_and_chunked_responses_are_retried_and_never_cached(self):
        class SocketBuffer:
            def __init__(self, raw):
                self.raw = raw

            def makefile(self, *_):
                return BytesIO(self.raw)

        partial = HTTPResponse(SocketBuffer(b"HTTP/1.1 200 OK\r\nContent-Length: 60\r\n\r\n" + b'{"data": []}'))
        chunked = HTTPResponse(SocketBuffer(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                                            b"20\r\nsynthetic-secret"))
        partial.begin()
        chunked.begin()
        self.open.side_effect = [partial, chunked]
        with self.assertRaisesRegex(client.DataError, "truncated HTTP response") as error:
            self.source.cg(config.NEW_POOLS)
        self.assertNotIn("synthetic-secret", str(error.exception))
        self.assertEqual(self.open.call_count, 2)
        self.assertFalse(list(self.cache.rglob("*.json")))

    def test_bad_json_fast_fails_without_retry_or_cache(self):
        bodies = (b'{"data": [NaN]}', b'{"data": [1e999]}', b'{"data": ["\xff"]}',
                  b'{"data": ' + b"[" * 2000 + b"]" * 2000 + b"}", b'{"data": [')
        self.open.side_effect = [BytesIO(raw) for raw in bodies]
        for raw in bodies:
            with self.subTest(prefix=raw[:30]):
                with self.assertRaisesRegex(client.DataError, "invalid JSON response"):
                    self.source.cg(config.NEW_POOLS)
        self.assertEqual(self.open.call_count, len(bodies))
        self.assertFalse(list(self.cache.rglob("*.json")))

    def test_oversized_response_fails_without_retry_or_cache(self):
        self.open.return_value = BytesIO(b"data" * 10)
        with patch.object(client, "MAX_RESPONSE_BYTES", 32):
            with self.assertRaisesRegex(client.DataError, "JSON response too large"):
                self.source.cg(config.NEW_POOLS)
        self.open.assert_called_once()
        self.assertFalse(list(self.cache.rglob("*.json")))

    def test_atomic_json_round_trips_non_ascii_and_lone_surrogate(self):
        path = self.cache / "snapshot.json"
        payload = {"pool": "池\ud800"}
        client.atomic_json(path, payload)
        self.assertEqual(json.loads(path.read_bytes()), payload)
        self.assertIn(b"\\ud800", path.read_bytes())
        self.assertFalse(list(self.cache.rglob("*.tmp")))
