from copy import deepcopy
from datetime import timedelta
from unittest import TestCase

from poolscout.client import DEMO_TIME
from poolscout.domain import (
    ABSENT, PROGRAMS, Authority, authority_signals, cg_authority, count,
    market_signals, number, rpc_authorities, valid_address,
)


MINT = "So11111111111111111111111111111111111111112"
POOL = "11111111111111111111111111111111"


def baseline():
    return {
        "reserve_in_usd": "25000",
        "pool_created_at": (DEMO_TIME - timedelta(minutes=30)).isoformat(),
        "transactions": {"h1": {"buys": 5, "sells": 5}},
        "volume_usd": {"h1": "75000"},
        "price_change_percentage": {"m5": "24.9999", "h1": "-59.9999"},
    }


def signals(**overrides):
    return market_signals({"attributes": baseline() | overrides}, DEMO_TIME, POOL)


def rpc_result(program="spl-token"):
    return {"result": {"context": {"slot": 42}, "value": {
        "owner": PROGRAMS[program], "executable": False,
        "data": {"program": program, "parsed": {"type": "mint", "info": {
            "isInitialized": True, "mintAuthority": MINT, "freezeAuthority": None,
        }}},
    }}}


class MarketRulesTest(TestCase):
    def test_inclusive_safe_liquidity_age_trade_and_turnover_boundaries(self):
        self.assertEqual(signals(), [])

    def test_exact_threshold_crossings_and_point_weights(self):
        records = [
            ({"reserve_in_usd": "24999.99", "volume_usd": {"h1": "74999.97"}}, "thin", 25),
            ({"pool_created_at": (DEMO_TIME - timedelta(minutes=30) + timedelta(microseconds=1)).isoformat()}, "young", 15),
            ({"transactions": {"h1": {"buys": 5, "sells": 4}}}, "quiet", 10),
            ({"volume_usd": {"h1": "75000.01"}}, "turnover", 15),
            ({"price_change_percentage": {"m5": "-25", "h1": "-59.9999"}}, "price_move", 20),
            ({"price_change_percentage": {"m5": "24.9999", "h1": "60"}}, "price_move", 20),
        ]
        for fields, code, points in records:
            with self.subTest(code=code, fields=fields):
                actual = signals(**fields)
                self.assertEqual([(s.code, s.points, s.source) for s in actual], [(code, points, POOL)])
                self.assertTrue(actual[0].detail)

    def test_imbalance_sample_minimum_and_inclusive_sell_share(self):
        for buys, sells, flagged in ((18, 1, False), (18, 2, True), (2, 18, True),
                                     (17, 3, False), (3, 17, False), (20, 0, True)):
            with self.subTest(buys=buys, sells=sells):
                rows = signals(transactions={"h1": {"buys": buys, "sells": sells}})
                self.assertEqual([(s.code, s.points) for s in rows], [("imbalance", 15)] if flagged else [])

    def test_5m_and_1h_shocks_charge_once(self):
        actual = signals(price_change_percentage={"m5": "25", "h1": "-60"})
        self.assertEqual([(s.code, s.points) for s in actual], [("price_move", 20)])
        self.assertIn("5m", actual[0].detail)
        self.assertIn("1h", actual[0].detail)

    def test_missing_fields_are_combined_and_not_coerced_to_zero(self):
        actual = signals(reserve_in_usd="NaN", pool_created_at=(DEMO_TIME + timedelta(seconds=1)).isoformat(),
                         transactions={"h1": {"buys": False, "sells": 1}},
                         volume_usd={"h1": "-1"}, price_change_percentage={"m5": "-101"})
        self.assertEqual([(s.code, s.points) for s in actual], [("missing_market", 10)])
        for item in (ABSENT, "USD reserve", "pool creation time", "1h buy/sell counts", "1h USD volume",
                     "5m price change", "1h price change"):
            self.assertIn(item, actual[0].detail)
        self.assertEqual([s.code for s in signals(reserve_in_usd="0")], ["thin"])


class AuthorityTest(TestCase):
    def test_provider_values_must_be_explicit(self):
        for value, expected in (("yes", "active"), (" No ", "revoked"), (None, "unknown"),
                                (False, "unknown"), ("", "unknown"), ("unknown", "unknown")):
            with self.subTest(value=value):
                self.assertEqual(cg_authority(value), expected)

    def test_rpc_mint_and_freeze_independent_for_both_token_programs(self):
        for program in PROGRAMS:
            with self.subTest(program=program):
                self.assertEqual(rpc_authorities(rpc_result(program)), ({"mint": "active", "freeze": "revoked"}, 42))

    def test_rpc_omitted_or_invalid_authority_never_becomes_revoked(self):
        response = rpc_result()
        info = response["result"]["value"]["data"]["parsed"]["info"]
        del info["freezeAuthority"]
        info["mintAuthority"] = "invalid"
        self.assertEqual(rpc_authorities(response), ({}, 42))

    def test_rpc_malformed_ownership_and_mint_shape_fail_closed(self):
        sample = rpc_result()
        for where, value in (
            (("owner",), PROGRAMS["spl-token-2022"]),
            (("executable",), True),
            (("data", "program"), ["spl-token"]),
            (("data", "parsed", "type"), "account"),
            (("data", "parsed", "info", "isInitialized"), "true"),
        ):
            with self.subTest(where=where):
                response = deepcopy(sample)
                parent = response["result"]["value"]
                for key in where[:-1]:
                    parent = parent[key]
                parent[where[-1]] = value
                self.assertEqual(rpc_authorities(response), ({}, None))
        self.assertEqual(rpc_authorities({"result": {"value": None}}), ({}, None))

    def test_active_and_unknown_charge_each_risk_category_once(self):
        authorities = [
            Authority(MINT, "mint", "active", "RPC, slot 42", "mint-link"),
            Authority(POOL, "mint", "active", "CG", "pool-link"),
            Authority(POOL, "freeze", "active", "CG", "pool-link"),
            Authority(None, "mint", "unknown", "missing", "feed-link"),
            Authority(MINT, "freeze", "unknown", "RPC", "mint-link"),
            Authority(MINT, "freeze", "revoked", "RPC, slot 42", "mint-link"),
        ]
        self.assertEqual([(s.code, s.points, s.source) for s in authority_signals(authorities)], [
            ("mint", 30, "mint-link"), ("mint", 0, "pool-link"), ("freeze", 25, "pool-link"),
            ("missing_authority", 15, "feed-link"), ("missing_authority", 0, "mint-link"),
        ])

    def test_address_and_number_validation(self):
        self.assertTrue(valid_address(MINT))
        self.assertTrue(valid_address(POOL))
        self.assertFalse(valid_address(POOL + "1"))
        self.assertFalse(valid_address(MINT[:-1] + "O"))
        for value in (True, "Infinity", "nan", "1e31", None, []):
            with self.subTest(value=value):
                self.assertIsNone(number(value))
        self.assertEqual(count("0"), 0)
        self.assertIsNone(count("1.5"))
