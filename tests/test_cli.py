import json
import re
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from poolscout import config
from poolscout.__main__ import main
from poolscout.client import DEMO_TIME, FIXTURES, DataError, DemoSource, Reply
from poolscout.domain import ABSENT
from poolscout.render import report as render_report
from poolscout.service import Agent


ORBIT = "FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ"
BEACON = "FPf9hUHfHBZbxWbnod3akUA9L9kEGJvfYL6CsHYZADQ3"
NEEDLE = "BQUabAM1yFfPQ5Zv1AvyzbBizTFm9MKZK2dUMsiK6f44"
HUSH = "6G7ZceahSffpVN9oxkEDT6cVtwF9u5x53fW9AFubUD9z"
ORBIT_MAIN_POOL = "AxhL7Z5jokYYF2UD1ySGkHPsmgnjisW5GXXgCfhYsKyW"


class CliTest(TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory())) / "cache"
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("unexpected TCP connection")))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS lookup")))
        self.enterContext(patch("poolscout.client.build_opener", side_effect=AssertionError("unexpected HTTP opener")))

    def invoke(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = main([*args, "--cache-dir", str(self.cache)])
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def checked_demo(self, *args):
        rc, out, err = self.invoke(*args)
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("OFFLINE DEMO", out)
        self.assertFalse(self.cache.exists(), "demo must not write a live cache or snapshot")
        return out

    def test_scout_demo_has_auditable_ordered_scores_and_fixture_links(self):
        out = self.checked_demo("--demo", "scout")
        self.assertIn("**1 PASS · 3 FLAGGED**", out)
        self.assertIn("../poolscout/fixtures/new_pools.json", out)
        self.assertIn("../poolscout/fixtures/rpc.json", out)
        self.assertIn("../poolscout/fixtures/token_info.json", out)
        headings = [line for line in out.splitlines() if line.startswith("### ") and "/100" in line]
        self.assertEqual(len(headings), 4)
        for heading, name, score in zip(headings, ("Wrapped SOL / Comet", "Beacon / Needle", "Hush / USDC", "Orbit / USDC"),
                                        (100, 60, 25, 0)):
            self.assertIn(name, heading)
            self.assertIn(f"— {score}/100", heading)
        self.assertIn(f"Mint authority for `{NEEDLE}`: active", out)
        self.assertIn(f"Mint authority for `{HUSH}`: Data unavailable", out)
        self.assertIn("1h buys/sells", out)
        self.assertEqual(self.checked_demo("scout", "--demo"), out)

    def test_scout_fixture_scores_derive_from_evidence_and_cap_at_100(self):
        scout = Agent(DemoSource()).scout(4)
        rows = scout["pools"]
        manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["synthetic"])
        self.assertEqual([(r["address"], r["name"], r["score"]) for r in rows],
                         [(r["address"], r["name"], r["score"]) for r in manifest["expected_scout"]])
        self.assertEqual([r["score"] for r in rows], [100, 25, 0, 60])
        self.assertGreater(sum(s["points"] for s in rows[0]["signals"]), 100)
        self.assertEqual([{s["code"] for s in r["signals"]} for r in rows], [
            {"thin", "young", "imbalance", "turnover", "price_move", "freeze"},
            {"missing_market", "missing_authority"}, set(), {"quiet", "price_move", "mint"},
        ])
        self.assertEqual({a["kind"]: a["state"] for a in rows[1]["authorities"]},
                         {"mint": "unknown", "freeze": "revoked"})
        self.assertEqual({a["state"] for a in rows[2]["authorities"]}, {"revoked"})
        self.assertEqual(scout["market_at"], DEMO_TIME.isoformat())

    def test_report_demo_covers_price_history_pool_holder_security_and_same_category(self):
        out = self.checked_demo("report", ORBIT, "--demo")
        self.assertIn(ORBIT, out)
        checks = [
            ("Token price:", "$0.0124", "token_data.json"),
            ("Recent USD range", "$0.0082", "$0.0156", "pool_ohlcv.json"),
            ("Returned daily candles:", "7 (", "pool_ohlcv.json"),
            ("Holder count:", "1,284", "token_info.json"),
            ("Top-ten holder share", "27.40%", "token_info.json"),
            ("Mint authority:", "revoked", "rpc.json"),
            ("Freeze authority:", "revoked", "token_info.json"),
            ("Subject reference pool:", "token_pools.json"),
        ]
        for prefix, *parts in checks:
            with self.subTest(prefix=prefix):
                line = next((line for line in out.splitlines() if line.startswith(f"- {prefix}")), "")
                self.assertTrue(line)
                for part in parts:
                    self.assertIn(part, line)
        self.assertIn("## Same-category comparison", out)
        self.assertIn("(../poolscout/fixtures/new_pools.json)", out)
        report = Agent(DemoSource()).report(ORBIT)
        self.assertEqual(report["main"].address, ORBIT_MAIN_POOL)
        self.assertEqual((report["history"]["low"], report["history"]["high"], report["history"]["candles"]),
                         (Decimal("0.0082"), Decimal("0.0156"), 7))
        self.assertEqual([peer[0] for peer in report["peers"]], [BEACON])

    def test_report_demo_holder_fallback_lists_actual_source(self):
        out = self.checked_demo("--demo", "report", BEACON)
        self.assertIn("38.00% ([source](../poolscout/fixtures/top_holders.json))", out)

    def test_report_handles_documented_honeypot_enum(self):
        result = Agent(DemoSource()).report(ORBIT)
        for raw, expected in ((True, "flagged"), (False, "no flag reported"),
                              ("unknown", ABSENT), (0, ABSENT)):
            with self.subTest(raw=raw):
                data = dict(result, info=dict(result["info"], is_honeypot=raw))
                self.assertIn(f"Provider honeypot field: {expected} (", render_report(data, "demo"))

    def test_brief_demo_today_vs_latest_scan_and_scope(self):
        out = self.checked_demo("brief", "--demo")
        self.assertIn(f"UTC day: **{DEMO_TIME.date().isoformat()}**", out)
        self.assertIn("**New today: 3**", out)
        self.assertIn("(1 PASS · 2 FLAGGED)", out)
        self.assertIn("**Latest scan: 4 screened · 1 PASS · 3 FLAGGED**", out)
        self.assertIn("network-wide launches", out)
        self.assertIn("Beacon / Needle", out)
        limited = self.checked_demo("brief", "--demo", "--limit", "1")
        self.assertIn("**Latest scan: 1 screened · 0 PASS · 1 FLAGGED**", limited)
        self.assertNotIn("Beacon / Needle", limited)

    def test_bad_input_and_uncovered_demo_mint_exit_nonzero(self):
        cases = (("--demo", "report", "not-a-mint"), ("scout", "--demo", "--limit", "0"),
                 ("scout", "--demo", "--limit", "21"))
        for args in cases:
            with self.subTest(args=args):
                rc, out, err = self.invoke(*args)
                self.assertEqual((rc, out), (2, ""))
                self.assertIn("error:", err)
        rc, out, err = self.invoke("report", "11111111111111111111111111111111", "--demo")
        self.assertEqual((rc, err), (2, ""))
        self.assertIn("Data unavailable", out)
        self.assertIn("fixture coverage absent", out)
        self.assertFalse(self.cache.exists())

    def test_live_brief_reuses_last_successful_snapshot_without_upstream(self):
        source = Mock(mode="live")
        source.cg.return_value = Reply({"data": []}, DEMO_TIME)
        with patch("poolscout.__main__.LiveSource", return_value=source):
            rc, _, err = self.invoke("scout")
            self.assertEqual((rc, err), (0, ""))
            source.cg.assert_called_once_with(config.NEW_POOLS, {"page": 1})
            snapshot = self.cache / "latest-scout-v1.json"
            raw = snapshot.read_bytes()
            self.assertEqual(json.loads(raw)["pools"], [])
            source.cg.side_effect = DataError("simulated upstream outage")
            rc, _, err = self.invoke("scout")
            self.assertEqual(rc, 2)
            self.assertIn("simulated upstream outage", err)
            self.assertEqual(snapshot.read_bytes(), raw)
            source.cg.side_effect = None
            source.cg.return_value = Reply({"data": [{"malformed": True}]}, DEMO_TIME)
            rc, _, err = self.invoke("scout")
            self.assertEqual(rc, 2)
            self.assertIn("pool payload", err)
            self.assertEqual(snapshot.read_bytes(), raw)
        with patch("poolscout.__main__.LiveSource", side_effect=AssertionError("snapshot reuse reached live source")):
            rc, out, err = self.invoke("brief")
            self.assertEqual((rc, err), (0, ""))
            self.assertIn("saved scout snapshot", out)

    def test_rendered_fixture_links_resolve_to_shipped_files(self):
        out = "\n".join((self.checked_demo("--demo", "scout"), self.checked_demo("--demo", "report", ORBIT),
                         self.checked_demo("--demo", "report", BEACON)))
        names = set(re.findall(r"\.\./poolscout/fixtures/([a-z_]+\.json)\)", out))
        self.assertGreaterEqual(len(names), 7)
        for name in names:
            with self.subTest(name=name):
                self.assertIsInstance(json.loads((FIXTURES / name).read_text(encoding="utf-8")), dict)
