import json
from datetime import timedelta
from email.message import Message
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from poolscout import client, config


class LiveTransportTest(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.cache = Path(temp)
        self.enterContext(patch.dict("os.environ", {
            "COINGECKO_API_BASE": "https://api.coingecko.com/api/v3",
            "COINGECKO_API_KEY": "synthetic-secret",
            "SOLANA_RPC_URL": "https://rpc.invalid",
        }))
        self.enterContext(patch.object(client, "now", return_value=client.DEMO_TIME))
        self.sleep = self.enterContext(patch.object(client.time, "sleep"))
        self.clock = self.enterContext(patch.object(client.time, "monotonic", return_value=100.0))
        self.wall = self.enterContext(patch.object(client.time, "time", return_value=client.DEMO_TIME.timestamp()))
        self.open = self.enterContext(patch.object(client, "build_opener")).return_value.open
        self.source = client.LiveSource(self.cache)

    @staticmethod
    def response(payload):
        return BytesIO(json.dumps(payload).encode("utf-8"))

    def test_fresh_cache_reused_by_distinct_instances_and_never_stores_key(self):
        self.open.return_value = self.response({"data": [1]})
        reply = self.source.cg(config.NEW_POOLS, {"page": 1, "include": "base_token"})
        self.assertEqual(reply.payload, {"data": [1]})
        request = self.open.call_args.args[0]
        self.assertEqual(request.get_header("X-cg-demo-api-key"), "synthetic-secret")
        self.assertEqual(request.full_url.split("?")[1], "include=base_token&page=1")
        again = client.LiveSource(self.cache).cg(config.NEW_POOLS, {"include": "base_token", "page": 1})
        self.assertEqual(again, reply)
        self.open.assert_called_once()
        entries = list((self.cache / "http").iterdir())
        self.assertEqual(len(entries), 1)
        self.assertNotIn("synthetic-secret", entries[0].read_text(encoding="utf-8"))

    def test_stale_cache_refresh_uses_host_request_spacing(self):
        self.open.side_effect = [self.response({"data": [1]}), self.response({"data": [2]})]
        self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": [1]})
        with patch.object(client, "now", return_value=client.DEMO_TIME + timedelta(seconds=config.MARKET_TTL + 1)):
            self.clock.return_value += 0.5
            self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": [2]})
        self.assertEqual(self.open.call_count, 2)
        self.assertAlmostEqual(self.sleep.call_args.args[0], config.REQUEST_GAP - 0.5)

    def test_http_429_stops_uncached_calls_to_same_host_only(self):
        headers = Message()
        headers["Retry-After"] = "42"
        self.open.side_effect = [self.response({"data": []}),
                                 HTTPError("https://provider.invalid/?secret=synthetic-secret", 429, "rate limit",
                                           headers, BytesIO(b"synthetic-secret")),
                                 self.response({"result": {"value": None}})]
        self.source.cg(config.NEW_POOLS)
        with self.assertRaisesRegex(client.DataError, r"HTTP 429 \(Retry-After: 42s\)") as err:
            self.source.cg(config.NEW_POOLS, {"page": 2})
        self.assertNotIn("synthetic-secret", str(err.exception))
        with self.assertRaisesRegex(client.DataError, "skipped after HTTP 429"):
            self.source.cg(config.NEW_POOLS, {"page": 3})
        self.assertEqual(self.source.cg(config.NEW_POOLS).payload, {"data": []})
        self.assertEqual(self.source.rpc("test-mint").payload, {"result": {"value": None}})
        self.assertEqual(self.open.call_count, 3)
        request = self.open.call_args.args[0]
        self.assertIsNone(request.get_header("X-cg-demo-api-key"))
        self.assertEqual(json.loads(request.data), {"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
                         "params": ["test-mint", {"encoding": "jsonParsed", "commitment": "finalized"}]})

    def test_retry_after_survives_new_instance_and_expires_at_deadline(self):
        headers = Message()
        headers["Retry-After"] = "42"
        self.open.side_effect = [HTTPError("https://provider.invalid", 429, "rate limit", headers, BytesIO()),
                                 self.response({"data": []})]
        with self.assertRaisesRegex(client.DataError, "HTTP 429"):
            self.source.cg(config.NEW_POOLS)
        self.wall.return_value += 41
        with self.assertRaisesRegex(client.DataError, "HTTP 429 cooldown still active"):
            client.LiveSource(self.cache).cg(config.NEW_POOLS)
        self.open.assert_called_once()
        self.wall.return_value += 1
        self.assertEqual(client.LiveSource(self.cache).cg(config.NEW_POOLS).payload, {"data": []})
        self.assertEqual(self.open.call_count, 2)

    def test_invalid_envelope_fails_without_cache(self):
        self.open.side_effect = [BytesIO(b"not json"), self.response({"errors": [{"detail": "synthetic-secret"}]})]
        with self.assertRaisesRegex(client.DataError, "invalid JSON response"):
            self.source.cg(config.NEW_POOLS)
        with self.assertRaisesRegex(client.DataError, "missing market data envelope") as err:
            self.source.cg(config.NEW_POOLS)
        self.assertNotIn("synthetic-secret", str(err.exception))
        self.assertFalse(list(self.cache.rglob("*.json")))

    def test_invalid_endpoint_is_rejected_before_request(self):
        with patch.dict("os.environ", {"SOLANA_RPC_URL": "http://user:synthetic-secret@rpc.invalid"}):
            with self.assertRaisesRegex(client.DataError, "SOLANA_RPC_URL must be an HTTPS URL") as err:
                client.LiveSource(self.cache)
        self.assertNotIn("synthetic-secret", str(err.exception))
        self.open.assert_not_called()
