"""Read-only workflows: discover, enrich, score, compare and snapshot."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import NamedTuple

from . import config as cfg
from .client import DEMO_TIME, DataError, now
from .domain import (ABSENT, Authority, authority_signals, cg_authority, count, get,
                     market_signals, number, related_address, resource_attrs, rpc_authorities,
                     time_value, valid_address)

GT = "https://www.geckoterminal.com/solana"
NEW_DOC = "https://docs.coingecko.com/reference/latest-pools-network"
SCORE_CAP = 100


def fixture(name):
    return f"../poolscout/fixtures/{name}.json"


def source_link(mode, kind, address=None, fixture_name=None):
    if mode == "demo":
        return fixture(fixture_name or ("new_pools" if kind == "feed" else kind))
    if kind == "feed":
        return NEW_DOC
    if kind == "rpc":
        return f"https://explorer.solana.com/address/{address}"
    return f"{GT}/{'pools' if kind == 'pool' else 'tokens'}/{address}"


class Pool(NamedTuple):
    address: str
    name: str
    raw: dict
    base: str | None
    quote: str | None


class PoolPrice(NamedTuple):
    pool: Pool
    side: str
    usd: Decimal


class AuthorityCheck(NamedTuple):
    kind: str
    coingecko: str
    rpc: str
    slot: int | None

    @property
    def status(self):
        if "unknown" in (self.coingecko, self.rpc):
            return "unavailable"
        return "agrees" if self.coingecko == self.rpc else "conflicts"


def read_pools(reply):
    rows = reply.payload.get("data")
    if not isinstance(rows, list):
        raise DataError("CoinGecko pool payload: expected an array")
    pools, ignored = {}, 0
    for row in rows:
        a = get(row, "attributes")
        addr = get(a, "address")
        if (get(row, "type") != "pool" or not valid_address(addr)
                or get(row, "id") != f"solana_{addr}" or addr in pools):
            ignored += 1
            continue
        name = get(a, "name")
        pools[addr] = Pool(addr, name if isinstance(name, str) and name.strip() else "Unnamed pool",
                           row, related_address(row, "base_token"), related_address(row, "quote_token"))
    if rows and not pools:
        raise DataError("CoinGecko pool payload: no valid Solana pool rows in a non-empty response")
    return list(pools.values()), ignored


def token_categories(attrs):
    values = attrs.get("gt_category_ids")
    return {x.strip() for x in values if isinstance(x, str) and x.strip()} if isinstance(values, list) else set()


def pool_price_comparison(pools, mint, observed_at):
    prices = []
    for p in pools:
        # Use only the USD field for the requested side of an unambiguous pair.
        if mint == p.base and p.quote and p.quote != mint:
            side = "base"
        elif mint == p.quote and p.base and p.base != mint:
            side = "quote"
        else:
            continue
        value = number(get(p.raw, "attributes", side + "_token_price_usd"), at_least=0)
        if value is not None and value > 0:
            prices.append(PoolPrice(p, side, value))
    spread = None
    if len(prices) >= 2:
        low, high = min(p.usd for p in prices), max(p.usd for p in prices)
        spread = (high - low) / low * 100
    return {"prices": prices, "compared_candidates": len(pools), "observed_at": observed_at,
            "spread_pct": spread}


class Agent:
    def __init__(self, source):
        self.source = source
        self.mode = source.mode
        self.notes = []
        self.info_cache = {}
        self.authority_cache = {}
        self.rpc_authority_cache = {}

    def warn(self, msg):
        if msg not in self.notes:
            self.notes.append(msg)

    def optional(self, func, *args):
        try:
            return func(*args)
        except DataError as e:
            self.warn(str(e))
            return None

    def token_attrs(self, path, mint):
        reply = self.optional(self.source.cg, path)
        if reply is None:
            return {}
        a = resource_attrs(reply.payload)
        if a.get("address") != mint or get(reply.payload, "data", "id") != f"solana_{mint}":
            self.warn("CoinGecko token resource: missing or mismatched Solana mint")
            return {}
        return a

    def info(self, mint):
        if mint not in self.info_cache:
            self.info_cache[mint] = self.token_attrs(f"{cfg.TOKENS}/{mint}/info", mint)
        return self.info_cache[mint]

    def rpc_authority(self, mint):
        if mint not in self.rpc_authority_cache:
            reply = self.optional(self.source.rpc, mint)
            self.rpc_authority_cache[mint] = rpc_authorities(reply.payload) if reply is not None else ({}, None)
        return self.rpc_authority_cache[mint]

    def authority_checks(self, mint):
        info = self.info(mint)
        states, slot = self.rpc_authority(mint)
        return [AuthorityCheck(kind, cg_authority(info.get(kind + "_authority")), states.get(kind, "unknown"), slot)
                for kind in ("mint", "freeze")]

    def authority(self, mint):
        if mint is None:
            return [Authority(None, kind, "unknown", "pool token relationship absent",
                              source_link(self.mode, "feed")) for kind in ("mint", "freeze")]
        if mint in self.authority_cache:
            return self.authority_cache[mint]
        a = self.info(mint)
        states = {kind: cg_authority(a.get(kind + "_authority")) for kind in ("mint", "freeze")}
        rpc_states, slot = {}, None
        if "unknown" in states.values():
            rpc_states, slot = self.rpc_authority(mint)
        result = []
        for kind, state in states.items():
            if state != "unknown":
                result.append(Authority(mint, kind, state, "CoinGecko token info",
                                        source_link(self.mode, "token", mint, "token_info")))
            else:
                state = rpc_states.get(kind, "unknown")
                origin = "Solana RPC"
                if slot is not None:
                    origin += f", slot {slot}"
                result.append(Authority(mint, kind, state, origin,
                                        source_link(self.mode, "rpc", mint, "rpc")))
        self.authority_cache[mint] = result
        return result

    def scout(self, limit):
        reply = self.source.cg(cfg.NEW_POOLS, {"page": 1})
        pools, ignored = read_pools(reply)
        rows = []
        for p in pools[:limit]:
            mints = list(dict.fromkeys((p.base, p.quote)))
            if any(m and m not in cfg.ANCHORS for m in mints):
                mints = [m for m in mints if m not in cfg.ANCHORS]
            authorities = [a for mint in mints for a in self.authority(mint)]
            signals = market_signals(p.raw, reply.fetched_at, p.address) + authority_signals(authorities)
            a = p.raw["attributes"]
            rows.append({
                "address": p.address, "name": p.name, "created": a.get("pool_created_at") if
                isinstance(a.get("pool_created_at"), str) else None,
                "reserve": a.get("reserve_in_usd"), "h1_volume": get(a, "volume_usd", "h1"),
                "h1_buys": get(a, "transactions", "h1", "buys"),
                "h1_sells": get(a, "transactions", "h1", "sells"),
                "m5_change": get(a, "price_change_percentage", "m5"),
                "h1_change": get(a, "price_change_percentage", "h1"),
                "authorities": [asdict(a) for a in authorities],
                "signals": [asdict(s) for s in signals], "score": min(SCORE_CAP, sum(s.points for s in signals)),
            })
        return {"version": 1, "mode": self.mode, "market_at": reply.fetched_at.isoformat(),
                "run_at": (DEMO_TIME if self.mode == "demo" else now()).isoformat(),
                "limit": limit, "page_pools": len(pools), "ignored": ignored, "pools": rows, "notes": self.notes}

    def report(self, mint):
        token = self.token_attrs(f"{cfg.TOKENS}/{mint}", mint)
        info = self.info(mint)
        reply = self.optional(self.source.cg, f"{cfg.TOKENS}/{mint}/pools",
                              {"page": 1, "sort": "h24_volume_usd_desc"})
        pools, pools_observed_at = [], None
        if reply:
            try:
                candidates, _ = read_pools(reply)
                pools = [p for p in candidates if mint in (p.base, p.quote)]
                pools_observed_at = reply.fetched_at
            except DataError as e:
                self.warn(str(e))
        pools.sort(key=lambda p: number(get(p.raw, "attributes", "reserve_in_usd"), at_least=0)
                   or Decimal(0), reverse=True)
        # The first pool with a usable reserve and the correct mint is the chart source.
        main = next((p for p in pools if number(get(p.raw, "attributes", "reserve_in_usd"), at_least=0)
                     is not None), None)
        authorities = self.authority(mint)
        evidence = {}
        if self.mode == "live":
            evidence["authority_checks"] = self.authority_checks(mint)
            evidence["pool_prices"] = pool_price_comparison(pools, mint, pools_observed_at)
        return {"mint": mint, "token": token, "info": info, "authorities": authorities,
                "pools": pools[:3], "main": main, "history": self.history(main, mint),
                "holders": self.holders(mint, info), "peers": self.peers(mint, info),
                "notes": self.notes, **evidence}

    def history(self, main, mint):
        if main is None:
            return None
        reply = self.optional(self.source.cg, f"{cfg.POOLS}/{main.address}/ohlcv/day",
                              {"currency": "usd", "limit": cfg.HISTORY_DAYS, "token": mint})
        if reply is None:
            return None
        # A token-specific chart returns the queried mint as its base.
        other = main.quote if mint == main.base else main.base if mint == main.quote else None
        if (not other or other == mint
                or get(reply.payload, "meta", "base", "address") != mint
                or get(reply.payload, "meta", "quote", "address") != other):
            self.warn("CoinGecko OHLCV: pool metadata did not match the pool token pair")
            return None
        values = resource_attrs(reply.payload).get("ohlcv_list")
        if not isinstance(values, list):
            return None
        by_day = {}
        # Endpoint may omit days without trades. Keep only the stated calendar window,
        # including today's candle, and disclose the actual time coverage.
        today = reply.fetched_at.astimezone(timezone.utc).date()
        for row in values:
            if not isinstance(row, list) or len(row) != 6:
                continue
            t = count(row[0])
            op, hi, low, cl = (number(v, at_least=0) for v in row[1:5])
            if (t is None or t > reply.fetched_at.timestamp() or t % 86400
                    or None in (op, hi, low, cl) or not 0 < low <= min(op, cl) <= max(op, cl) <= hi):
                continue
            day = datetime.fromtimestamp(t, timezone.utc).date()
            if today - timedelta(days=cfg.HISTORY_DAYS - 1) <= day <= today:
                by_day[day] = (low, hi)
        if not by_day:
            return None
        return {"low": min(v[0] for v in by_day.values()), "high": max(v[1] for v in by_day.values()),
                "first": min(by_day), "last": max(by_day), "candles": len(by_day)}

    def holders(self, mint, info):
        summary = get(info, "holders")
        share = number(get(summary, "distribution_percentage", "top_10"), at_least=0, at_most=100)
        count_holders = count(get(summary, "count"))
        stamp = time_value(get(summary, "last_updated"))
        if share is not None:
            return count_holders, share, stamp, "token_info"
        reply = self.optional(self.source.cg, f"{cfg.TOKENS}/{mint}/top_holders", {"holders": 10})
        if reply is not None and get(reply.payload, "data", "id") == f"solana_{mint}":
            a = resource_attrs(reply.payload)
            rows = a.get("holders")
            if isinstance(rows, list):
                parsed = [(count(get(r, "rank")), get(r, "address"),
                           number(get(r, "percentage"), at_least=0, at_most=100)) for r in rows]
                top = [r for r in parsed if r[0] is not None and 1 <= r[0] <= 10]
                if (len(top) == 10 and {r[0] for r in top} == set(range(1, 11))
                        and all(valid_address(r[1]) and r[2] is not None for r in top)
                        and len({r[1] for r in top}) == 10):
                    total = sum(r[2] for r in top)
                    if total <= 100:
                        return count_holders, total, time_value(a.get("last_updated_at")), "top_holders"
        return count_holders, None, None, "token_info"

    def peers(self, mint, info):
        categories = token_categories(info)
        if not categories:
            return []
        reply = self.optional(self.source.cg, cfg.NEW_POOLS, {"page": 1})
        if reply is None:
            return []
        try:
            pools, _ = read_pools(reply)
        except DataError as e:
            self.warn(str(e))
            return []
        seen = {mint} | cfg.ANCHORS
        peers = []
        inspected = 0
        for p in pools:
            candidate = p.base
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            inspected += 1
            other = self.info(candidate)
            common = sorted(categories & token_categories(other))
            if common:
                a = p.raw["attributes"]
                peers.append((candidate, other.get("symbol"), common, p.address,
                              number(a.get("reserve_in_usd"), at_least=0),
                              number(get(a, "volume_usd", "h24"), at_least=0)))
            if len(peers) >= cfg.PEER_RESULTS or inspected >= cfg.PEER_CANDIDATES:
                break
        return peers
