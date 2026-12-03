from datetime import timedelta
from decimal import Decimal
from unittest import TestCase

from poolscout import config
from poolscout.client import DEMO_TIME, DataError, Reply
from poolscout.service import Agent, Pool, read_pools, source_link


MINT = "FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ"
QUOTE = "So11111111111111111111111111111111111111112"
POOL = "AxhL7Z5jokYYF2UD1ySGkHPsmgnjisW5GXXgCfhYsKyW"
TOKEN_PATH = f"{config.TOKENS}/{MINT}"
OHLCV_PATH = f"{config.POOLS}/{POOL}/ohlcv/day"


class InMemorySource:
    mode = "live"

    def __init__(self, payloads):
        self.payloads = payloads
        self.calls = []

    def cg(self, path, params=None):
        self.calls.append((path, params))
        if path not in self.payloads:
            raise DataError("test upstream unavailable")
        return Reply(self.payloads[path], DEMO_TIME)

    def rpc(self, mint):
        return self.cg("rpc/" + mint)


def timestamp(days=0, seconds=0):
    start = DEMO_TIME.replace(hour=0, minute=0, second=0)
    return int((start + timedelta(days=days, seconds=seconds)).timestamp())


def history_payload(values, *, base=MINT, quote=QUOTE):
    return {"data": {"attributes": {"ohlcv_list": values}},
            "meta": {"base": {"address": base}, "quote": {"address": quote}}}


def row(days=0, seconds=0, *, low="1.2", high="2.8"):
    return [timestamp(days, seconds), "2.2", high, low, "2", "10"]


def holder_payload(*, resource=MINT, omit=0, dupe=False, percentage="3.8"):
    # Each 32-character string decodes to exactly 32 bytes with leading zeroes.
    rows = [{"rank": i, "address": "1" * 31 + "23456789AB"[i - 1],
             "percentage": percentage} for i in range(1, 11) if i != omit]
    if dupe:
        rows[-1]["address"] = rows[0]["address"]
    return {"data": {"id": f"solana_{resource}", "attributes": {
        "holders": rows, "last_updated_at": DEMO_TIME.isoformat()}}}


class ReportServiceTest(TestCase):
    def test_history_filters_window_future_intraday_and_malformed_rows(self):
        source = InMemorySource({OHLCV_PATH: history_payload([
            row(-7, low="0.01", high="100"), row(-6, low="1", high="3"),
            row(-2, low="2.1", high="2.9"),  # Low exceeds close.
            row(-2, low="1.0", high="2.1"),  # High below open.
            row(-2, 1, low="0.01", high="100"),  # Not a daily candle start.
            row(0, low="1.1", high="3.2"), row(1, low="0.01", high="100"),
            [None, 2, 99, 1, 2, 3], {"close": 2},
        ])})
        actual = Agent(source).history(Pool(POOL, "pool", {}, MINT, QUOTE), MINT)
        today = DEMO_TIME.date()
        self.assertEqual(actual, {"low": Decimal("1"), "high": Decimal("3.2"),
                                  "first": today - timedelta(days=6), "last": today, "candles": 2})
        self.assertEqual(source.calls, [(OHLCV_PATH, {"currency": "usd", "limit": 7, "token": MINT})])

    def test_history_requires_matching_metadata_and_preserves_source_failure(self):
        source = InMemorySource({OHLCV_PATH: history_payload([row()], base=QUOTE, quote=MINT)})
        agent = Agent(source)
        main = Pool(POOL, "pool", {}, MINT, QUOTE)
        self.assertIsNone(agent.history(main, MINT))
        self.assertIn("pool metadata did not match", agent.notes[0])
        del source.payloads[OHLCV_PATH]
        self.assertIsNone(agent.history(main, MINT))
        self.assertIn("test upstream unavailable", agent.notes)
        self.assertIsNone(agent.history(None, MINT))
        self.assertEqual(len(source.calls), 2)

    def test_quote_side_mint_is_the_chart_base(self):
        main = Pool(POOL, "pool", {}, QUOTE, MINT)
        source = InMemorySource({OHLCV_PATH: history_payload([row()], base=MINT, quote=QUOTE)})
        self.assertEqual(Agent(source).history(main, MINT)["candles"], 1)
        for base, quote in [(QUOTE, MINT), (MINT, POOL), (MINT, MINT)]:
            with self.subTest(base=base, quote=quote):
                source.payloads[OHLCV_PATH] = history_payload([row()], base=base, quote=quote)
                self.assertIsNone(Agent(source).history(main, MINT))

    def test_precomputed_holder_summary_avoids_fallback(self):
        source = InMemorySource({})
        direct = {"holders": {"count": "1284", "distribution_percentage": {"top_10": "27.40"},
                              "last_updated": DEMO_TIME.isoformat()}}
        self.assertEqual(Agent(source).holders(MINT, direct), (1284, Decimal("27.40"), DEMO_TIME, "token_info"))
        self.assertEqual(source.calls, [])

    def test_top_holder_rows_require_exact_rank_coverage_and_identity(self):
        path = TOKEN_PATH + "/top_holders"
        direct = {"holders": {"count": 99, "distribution_percentage": {"top_10": "NaN"}}}
        source = InMemorySource({path: holder_payload()})
        self.assertEqual(Agent(source).holders(MINT, direct), (99, Decimal("38.0"), DEMO_TIME, "top_holders"))
        self.assertEqual(source.calls, [(path, {"holders": 10})])
        for props in ({"resource": QUOTE}, {"omit": 5}, {"dupe": True}, {"percentage": "10.001"},
                      {"percentage": "not available"}):
            with self.subTest(props=props):
                source.payloads[path] = holder_payload(**props)
                self.assertEqual(Agent(source).holders(MINT, direct), (99, None, None, "token_info"))

    def test_unavailable_report_does_not_manufacture_authority_market_or_peers(self):
        job = Agent(InMemorySource({})).report(MINT)
        self.assertEqual(job["token"], {})
        self.assertEqual(job["pools"], [])
        self.assertEqual(job["peers"], [])
        self.assertEqual([a.state for a in job["authorities"]], ["unknown", "unknown"])
        self.assertIsNone(job["main"])
        self.assertIsNone(job["history"])
        self.assertIsNone(job["holders"][1])
        self.assertEqual(job["notes"], ["test upstream unavailable"])

    def test_authority_evidence_uses_correct_provider_and_keeps_explicit_coin_gecko_state(self):
        from poolscout.domain import PROGRAMS

        info = {"data": {"id": f"solana_{MINT}", "attributes": {"address": MINT, "mint_authority": "no"}}}
        rpc = {"result": {"context": {"slot": 123}, "value": {
            "owner": PROGRAMS["spl-token"], "executable": False,
            "data": {"program": "spl-token", "parsed": {"type": "mint", "info": {
                "isInitialized": True, "mintAuthority": QUOTE, "freezeAuthority": QUOTE,
            }}},
        }}}
        source = InMemorySource({TOKEN_PATH + "/info": info, "rpc/" + MINT: rpc})
        agent = Agent(source)
        mint, freeze = agent.authority(MINT)
        self.assertEqual((mint.kind, mint.state, mint.origin), ("mint", "revoked", "CoinGecko token info"))
        self.assertEqual((freeze.kind, freeze.state, freeze.origin), ("freeze", "active", "Solana RPC, slot 123"))
        self.assertEqual(mint.evidence, f"https://www.geckoterminal.com/solana/tokens/{MINT}")
        self.assertEqual(freeze.evidence, f"https://explorer.solana.com/address/{MINT}")
        self.assertEqual(agent.authority(MINT), [mint, freeze])
        self.assertEqual(source.calls, [(TOKEN_PATH + "/info", None), ("rpc/" + MINT, None)])
        self.assertEqual(source_link("live", "pool", POOL), f"https://www.geckoterminal.com/solana/pools/{POOL}")

    def test_pool_rows_must_be_solana_resources_with_consistent_ids(self):
        valid = {"type": "pool", "id": f"solana_{POOL}", "attributes": {"address": POOL},
                 "relationships": {"base_token": {"data": {"id": f"solana_{MINT}"}},
                                   "quote_token": {"data": {"id": f"eth_{QUOTE}"}}}}
        reply = Reply({"data": [valid, valid, None, valid | {"id": f"eth_{POOL}"}]}, DEMO_TIME)
        rows, ignored = read_pools(reply)
        self.assertEqual((len(rows), ignored), (1, 3))
        self.assertEqual((rows[0].address, rows[0].base, rows[0].quote), (POOL, MINT, None))
