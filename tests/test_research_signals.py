"""Exercise the live presentation with deterministic, in-memory responses only."""
from decimal import Decimal
from unittest import TestCase

from poolscout import config, render
from poolscout.client import DEMO_TIME, DataError, DemoSource, Reply
from poolscout.domain import ABSENT, PROGRAMS
from poolscout.service import Agent, source_link


MINT = "FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ"
OTHER = "So11111111111111111111111111111111111111112"
TOKEN = f"{config.TOKENS}/{MINT}"
MINT_INFO = TOKEN + "/info"
POOLS = TOKEN + "/pools"


class MemorySource:
    mode = "live"

    def __init__(self, payloads, rpc=None):
        self.payloads = payloads
        self.cg_calls = []
        self.rpc_calls = []
        self.rpc_payload = rpc

    def cg(self, path, params=None):
        self.cg_calls.append((path, params))
        if path not in self.payloads:
            raise DataError("test CoinGecko unavailable")
        return Reply(self.payloads[path], DEMO_TIME)

    def rpc(self, mint):
        self.rpc_calls.append(mint)
        if self.rpc_payload is None:
            raise DataError("test Solana RPC unavailable")
        return Reply(self.rpc_payload, DEMO_TIME)


def token_payload(**attrs):
    return {"data": {"id": f"solana_{MINT}", "attributes": {"address": MINT, **attrs}}}


def pool_row(suffix, base, quote, **attrs):
    address = "1" * 31 + suffix
    relationships = {
        k: {"data": {"id": f"solana_{v}"}} for k, v in (("base_token", base), ("quote_token", quote)) if v
    }
    return {"type": "pool", "id": f"solana_{address}", "relationships": relationships,
            "attributes": {"address": address, "name": "Pool " + suffix, **attrs}}


def rpc_payload(*, owner=PROGRAMS["spl-token"], **fields):
    return {"result": {"context": {"slot": 1234}, "value": {
        "owner": owner, "executable": False,
        "data": {"program": "spl-token", "parsed": {"type": "mint", "info": {
            "isInitialized": True, **fields,
        }}},
    }}}


def payloads(pools, **authority):
    return {TOKEN: token_payload(name="Subject", price_usd="1.00024"),
            MINT_INFO: token_payload(holders={"distribution_percentage": {"top_10": "20"}}, **authority),
            POOLS: {"data": pools}}


class LiveResearchTest(TestCase):
    def test_same_pool_response_base_quote_alignment_and_linked_precise_spread(self):
        base = pool_row("2", MINT, OTHER, base_token_price_usd="1.00024", quote_token_price_usd="88.8")
        quote = pool_row("3", OTHER, MINT, base_token_price_usd="87.7", quote_token_price_usd="1.00057")
        missing = pool_row("4", MINT, None, base_token_price_usd="42")
        self_pair = pool_row("5", MINT, MINT, base_token_price_usd="43", quote_token_price_usd="44")
        unrelated = pool_row("6", OTHER, "1" * 32, base_token_price_usd="90.0")
        source = MemorySource(payloads([base, quote, missing, self_pair, quote, unrelated]))
        result = Agent(source).report(MINT)
        comparison = result["pool_prices"]
        expected = (Decimal("1.00057") - Decimal("1.00024")) / Decimal("1.00024") * 100
        self.assertEqual(comparison["observed_at"], DEMO_TIME)
        self.assertEqual(comparison["compared_candidates"], 4)
        self.assertEqual(comparison["spread_pct"], expected)
        self.assertEqual([(x.side, x.usd) for x in comparison["prices"]],
                         [("base", Decimal("1.00024")), ("quote", Decimal("1.00057"))])
        self.assertEqual(len(result["pools"]), 3)
        self.assertEqual(source.cg_calls, [(TOKEN, None), (MINT_INFO, None),
                                          (POOLS, {"page": 1, "sort": "h24_volume_usd_desc"})])
        out = render.report(result, "live")
        for row, side, value in ((base, "base", "1.00024"), (quote, "quote", "1.00057")):
            src = source_link("live", "pool", row["attributes"]["address"])
            self.assertIn(f"]({src}) · mint is **{side}**: ${value}", out)
        self.assertIn(f"**{expected:.6g}%**", out)
        token_src = source_link("live", "token", MINT)
        self.assertIn(f"usable prices: 2 of 4 mint-matching first-page pools ([token pool source]({token_src}))", out)

    def test_live_quote_display_caps_rows_and_keeps_first_page_extremes(self):
        for reference_price, shown_suffixes, expected_spread in (
            ("2", ["3", "6", "7"], Decimal("400")),
            ("0.5", ["3", "7"], Decimal("900")),
        ):
            with self.subTest(reference_price=reference_price):
                rows = [pool_row(suffix, MINT, OTHER, reserve_in_usd=reserve, base_token_price_usd=price)
                        for suffix, reserve, price in (("2", "600", None), ("3", "500", reference_price),
                                                       ("4", "400", "3"), ("5", "300", "2.5"),
                                                       ("6", "200", "1"), ("7", "100", "5"))]
                result = Agent(MemorySource(payloads(rows))).report(MINT)
                comparison = result["pool_prices"]
                self.assertEqual(len(comparison["prices"]), 5)
                self.assertEqual(comparison["spread_pct"], expected_spread)
                out = render.report(result, "live")
                self.assertIn("usable prices: 5 of 6 mint-matching first-page pools", out)
                self.assertIn(f"Showing {len(shown_suffixes)} of 5 usable quotes", out)
                self.assertIn(f"**{comparison['spread_pct']:.6g}%**", out)
                price_rows = [line for line in out.splitlines() if " · mint is " in line]
                self.assertEqual(len(price_rows), len(shown_suffixes))
                for line, suffix in zip(price_rows, shown_suffixes):
                    pool_src = source_link("live", "pool", "1" * 31 + suffix)
                    self.assertIn(f"[Pool {suffix}]({pool_src})", line)

    def test_nonpositive_malformed_and_opposite_prices_leave_partial_result(self):
        positive = pool_row("2", MINT, OTHER, base_token_price_usd="0.00000012345")
        for value in (None, "0", "-0.1", "Infinity", "NaN", "N/A", True):
            with self.subTest(value=value):
                bad = pool_row("3", OTHER, MINT, base_token_price_usd="25", quote_token_price_usd=value)
                result = Agent(MemorySource(payloads([bad, positive]))).report(MINT)
                self.assertIsNone(result["pool_prices"]["spread_pct"])
                self.assertEqual([x.pool.address for x in result["pool_prices"]["prices"]],
                                 [positive["attributes"]["address"]])
                out = render.report(result, "live")
                self.assertIn("usable prices: 1 of 2", out)
                self.assertIn(f"Spread: {ABSENT}", out)
                self.assertNotIn("mint is **quote**", out)

    def test_authority_independently_cross_checks_known_fields_and_links_each_source(self):
        source = MemorySource(payloads([], mint_authority="no", freeze_authority="yes"),
                              rpc_payload(mintAuthority=None, freezeAuthority=None))
        data = Agent(source).report(MINT)
        mint, freeze = data["authority_checks"]
        self.assertEqual((mint.coingecko, mint.rpc, mint.status, mint.slot), ("revoked", "revoked", "agrees", 1234))
        self.assertEqual((freeze.coingecko, freeze.rpc, freeze.status, freeze.slot), ("active", "revoked", "conflicts", 1234))
        self.assertEqual(source.rpc_calls, [MINT])
        self.assertEqual([a.state for a in data["authorities"]], ["revoked", "active"])
        out = render.report(data, "live")
        self.assertIn("usable prices: 0 of 0 mint-matching first-page pools", out)
        self.assertIn("finalized commitment", out)
        self.assertIn("Mint authority: **Agrees**", out)
        freeze_row = next(line for line in out.splitlines() if line.startswith("- Freeze authority:"))
        self.assertIn("**Conflicts**", freeze_row)
        self.assertIn(f"active ([CoinGecko token info]({source_link('live', 'token', MINT)}))", freeze_row)
        self.assertIn(f"revoked ([Solana RPC, slot 1234]({source_link('live', 'rpc', MINT)}))", freeze_row)

    def test_missing_vendor_field_uses_same_rpc_observation_as_fallback(self):
        source = MemorySource(payloads([], mint_authority="yes"), rpc_payload(mintAuthority=OTHER, freezeAuthority=None))
        agent = Agent(source)
        result = agent.report(MINT)
        mint, freeze = result["authority_checks"]
        self.assertEqual((mint.status, freeze.status), ("agrees", "unavailable"))
        self.assertEqual((freeze.coingecko, freeze.rpc), ("unknown", "revoked"))
        self.assertEqual(result["authorities"][1].state, "revoked")
        self.assertEqual(agent.authority_checks(MINT), result["authority_checks"])
        self.assertEqual(source.rpc_calls, [MINT])

    def test_malformed_rpc_account_or_one_missing_field_never_fills_missing_values(self):
        for rpc, expected in ((rpc_payload(owner=OTHER, mintAuthority=None), ["unknown", "unknown"]),
                              (rpc_payload(mintAuthority=None), ["revoked", "unknown"])):
            with self.subTest(expected=expected):
                source = MemorySource(payloads([], mint_authority="no", freeze_authority="yes"), rpc)
                checks = Agent(source).report(MINT)["authority_checks"]
                self.assertEqual([x.rpc for x in checks], expected)
                self.assertEqual(checks[1].status, "unavailable")
                self.assertEqual(source.rpc_calls, [MINT])

    def test_independent_outage_leaves_main_report_and_caches_attempted_rpc(self):
        data = payloads([], mint_authority="yes")
        del data[POOLS]
        source = MemorySource(data)
        agent = Agent(source)
        result = agent.report(MINT)
        self.assertEqual([a.status for a in result["authority_checks"]], ["unavailable", "unavailable"])
        self.assertIsNone(result["pool_prices"]["observed_at"])
        self.assertEqual(agent.authority_checks(MINT), result["authority_checks"])
        self.assertEqual(source.rpc_calls, [MINT])
        out = render.report(result, "live")
        self.assertIn("Token memo · Subject", out)
        self.assertIn(f"Pool page response: {ABSENT}", out)
        self.assertIn(f"usable prices: {ABSENT}", out)
        self.assertNotIn("usable prices: 0 of 0", out)
        self.assertIn(f"Spread: {ABSENT}", out)
        self.assertEqual(result["notes"], ["test CoinGecko unavailable", "test Solana RPC unavailable"])

    def test_live_scout_and_saved_brief_render_additive_totals_from_existing_signals(self):
        class LiveFixtures(DemoSource):
            mode = "live"

        demo = Agent(DemoSource()).scout(4)
        live = Agent(LiveFixtures()).scout(4)
        self.assertEqual([row["score"] for row in live["pools"]], [100, 25, 0, 60])
        self.assertEqual([row["score"] for row in demo["pools"]], [row["score"] for row in live["pools"]])
        total = sum(signal["points"] for signal in live["pools"][0]["signals"])
        self.assertGreater(total, 100)
        self.assertNotIn("Additive rule total", render.scout(demo))
        for out in (render.scout(live), render.brief(live, reused=True)):
            self.assertIn(f"Additive rule total: **{total}** points; after the 100-point cap: **100/100**", out)
            self.assertIn("Additive rule total: **0** points; after the 100-point cap: **0/100**", out)
