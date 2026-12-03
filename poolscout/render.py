"""Markdown outputs. Escape provider text; construct all external links locally."""
import html
import re
import unicodedata
from datetime import timezone

from .client import DEMO_TIME, now
from .domain import ABSENT, count, get, number, percent, time_value, usd, valid_address
from .service import SCORE_CAP, fixture, source_link

ATTRIBUTION = ("On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com/) "
               "via [CoinGecko API](https://www.coingecko.com/en/api/). "
               "Mint verification via [Solana](https://solana.com/developers/docs/rpc/http/getaccountinfo).")


def text(value, fallback=ABSENT):
    if not isinstance(value, str):
        return fallback
    value = " ".join(value.split())
    value = "".join(c for c in value if unicodedata.category(c)[0] != "C")[:96]
    return re.sub(r"([!#*\[\]_`|\\])", r"\\\1", html.escape(value, quote=False)) if value else fallback


def link(label, url):
    return f"[{label}]({url})"


def sourced(metric, url, label="source"):
    return f"{metric} ({link(label, url)})"


def raw_usd(v):
    return usd(number(v, at_least=0))


def quantity(v):
    x = count(v)
    return f"{x:,}" if x is not None else ABSENT


def heading(title, mode):
    sub = ("**OFFLINE DEMO — synthetic fixtures only.** Links point to sample JSON."
           if mode == "demo" else "**LIVE / cached public observations.**")
    return [f"# {title}", "", sub, ""]


def finish(lines, notes):
    if notes:
        lines += ["", "## Data availability", ""]
        lines += [f"- {text(n)}" for n in notes]
    lines += ["", ATTRIBUTION, "", "Read-only triage. A pass is not a safety rating or a trade recommendation."]
    return "\n".join(lines)


def reason_source(s, mode):
    src = s["source"]
    if valid_address(src):
        return source_link(mode, "pool", src, "new_pools")
    if (re.fullmatch(r"\.\./poolscout/fixtures/[a-z_]+\.json", src)
            or src.startswith(("https://www.geckoterminal.com/solana/tokens/",
                               "https://explorer.solana.com/address/",
                               "https://docs.coingecko.com/reference/latest-pools-network"))):
        return src
    return source_link(mode, "feed")


def show_row(lines, row, mode, extended):
    src = source_link(mode, "pool", row["address"], "new_pools")
    verdict = "FLAGGED" if row["signals"] else "PASS"
    lines += [f"### {verdict} · {link(text(row['name']), src)} — {row['score']}/{SCORE_CAP}", ""]
    if mode == "live":
        rule_total = sum(s["points"] for s in row["signals"])
        lines.append(f"- Additive rule total: **{rule_total}** points; after the {SCORE_CAP}-point cap: "
                     f"**{row['score']}/{SCORE_CAP}**.")
    if extended:
        reserve = raw_usd(row["reserve"])
        volume = raw_usd(row["h1_volume"])
        buys, sells = quantity(row["h1_buys"]), quantity(row["h1_sells"])
        m5, h1 = (percent(number(row[k], at_least=-100)) for k in ("m5_change", "h1_change"))
        stamp = time_value(row["created"])
        lines += [f"- Reserve {reserve}; 1h volume {volume}; 1h buys/sells {buys}/{sells}; "
                  f"5m / 1h move {m5} / {h1} ({link('pool evidence', src)})",
                  f"- Created: {sourced(fmt_time(stamp), src)}"]
        for a in row["authorities"]:
            subject = f"`{a['mint']}`" if a["mint"] else "unknown mint"
            status = a["state"] if a["state"] != "unknown" else ABSENT
            lines.append(f"- {a['kind'].title()} authority for {subject}: {status} "
                         f"({link(a['origin'], reason_source({'source': a['evidence']}, mode))})")
    if not row["signals"]:
        lines.append("- No configured screening rule fired.")
    for s in row["signals"]:
        points = f"+{s['points']}" if s["points"] else "already counted"
        lines.append(f"- {s['detail']} — {points} ({link('evidence', reason_source(s, mode))})")
    lines.append("")


def fmt_time(stamp):
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if stamp else ABSENT


def groups(rows):
    good = [p for p in rows if not p["signals"]]
    bad = sorted((p for p in rows if p["signals"]), key=lambda p: -p["score"])
    return good, bad


def scout(snapshot):
    mode = snapshot["mode"]
    src = source_link(mode, "feed")
    good, bad = groups(snapshot["pools"])
    lines = heading("PoolScout · Solana new-pool scout", mode)
    stamp = fmt_time(time_value(snapshot["market_at"]))
    lines += [f"Market response: {stamp} · {link('latest-pools source', src)}",
              f"Scanned **{len(good) + len(bad)}** of **{snapshot['page_pools']}** usable first-page pools "
              f"({snapshot['ignored']} duplicate or malformed rows omitted).",
              f"**{len(good)} PASS · {len(bad)} FLAGGED**", ""]
    for label, pool_list in (("Flagged pools", bad), ("Passed pools", good)):
        lines += [f"## {label}", ""]
        if not pool_list:
            lines += ["None in this sample.", ""]
        for row in pool_list:
            show_row(lines, row, mode, extended=True)
    return finish(lines, snapshot["notes"])


def brief(snapshot, reused):
    mode = snapshot["mode"]
    src = source_link(mode, "feed")
    today = (DEMO_TIME if mode == "demo" else now()).astimezone(timezone.utc).date()
    selected = snapshot["pools"]
    good, bad = groups(selected)
    created_times = [time_value(row["created"]) for row in selected]
    market_at = time_value(snapshot["market_at"])
    today_rows = [row for row, t in zip(selected, created_times) if
                  t is not None and market_at is not None and t <= market_at
                  and t.astimezone(timezone.utc).date() == today]
    today_good, today_bad = groups(today_rows)
    unknown_n = sum(t is None or (market_at is not None and t > market_at) for t in created_times)
    lines = heading("PoolScout · Daily brief", mode)
    context = "saved scout snapshot" if reused else "scout run for this brief"
    lines += [
        f"UTC day: **{today.isoformat()}** · {context}",
        f"Market response: {fmt_time(market_at)} · {link('latest-pools source', src)}",
        f"**New today: {len(today_rows)}** in this screened sample "
        f"({len(today_good)} PASS · {len(today_bad)} FLAGGED) · creation time unavailable: {unknown_n}.",
        f"**Latest scan: {len(selected)} screened · {len(good)} PASS · {len(bad)} FLAGGED**",
        "Counts describe the screened subset of the latest-pools page, not network-wide launches.",
        "The pass/flag totals include all pools in that scan, even if created on earlier days.", "",
    ]
    if market_at and market_at.astimezone(timezone.utc).date() < today:
        lines += ["**Stale for today:** this snapshot predates the UTC day above. Run a fresh scout.", ""]
    for label, pool_list in (("Flagged pools", bad), ("Passed pools", good)):
        lines += [f"## {label}", ""]
        if not pool_list:
            lines += ["None in this sample.", ""]
        for row in pool_list:
            show_row(lines, row, mode, extended=False)
    return finish(lines, snapshot["notes"])


def show_pool_price_comparison(lines, comparison, mode, token_src):
    prices = comparison["prices"]
    ranked = sorted(prices, key=lambda observation: observation.usd)
    shown = prices
    selection = ""
    if len(prices) > 3:
        # The report supplies candidates in descending reserve order. Skip missing
        # reserve rather than implying that a zero or last-known value was observed.
        reserve_pick = next((p for p in prices
                             if number(get(p.pool.raw, "attributes", "reserve_in_usd"), at_least=0) is not None), None)
        shown_addresses = {p.pool.address for p in (reserve_pick, ranked[0], ranked[-1]) if p is not None}
        shown = [p for p in prices if p.pool.address in shown_addresses]
        selection = (f" Showing {len(shown)} of {len(prices)} usable quotes: the price extremes and the "
                     "highest-reserve priced pool when available and distinct.")
    stamp = comparison["observed_at"]
    coverage = (f"{len(prices)} of {comparison['compared_candidates']} mint-matching first-page pools"
                if stamp is not None else ABSENT)
    lines += ["", "### Cross-pool USD prices for this mint", "",
              f"- Pool page response: {fmt_time(stamp)}; usable prices: {coverage} "
              f"({link('token pool source', token_src)}).{selection}"]
    for observation in shown:
        pool, side, value = observation
        src = source_link(mode, "pool", pool.address)
        lines.append(f"- {link(text(pool.name), src)} · mint is **{side}**: ${value:.10g}.")
    spread = comparison["spread_pct"]
    if spread is None:
        lines.append(f"- Spread: {ABSENT}; at least two usable pool prices are required.")
    else:
        low_src, high_src = [source_link(mode, "pool", ranked[i].pool.address) for i in (0, -1)]
        lines.append(f"- Spread (highest minus lowest, divided by lowest): **{spread:.6g}%**. "
                     f"See {link('low pool', low_src)} and {link('high pool', high_src)}. "
                     "The response groups provider observations; individual trades can have different times.")


def show_authority_checks(lines, checks, info_src, rpc_src):
    lines += ["CoinGecko token info cross-checked with Solana RPC at finalized commitment.", ""]
    for check in checks:
        cg_state = check.coingecko if check.coingecko != "unknown" else ABSENT
        rpc_state = check.rpc if check.rpc != "unknown" else ABSENT
        rpc_label = "Solana RPC" if check.slot is None else f"Solana RPC, slot {check.slot}"
        lines.append(f"- {check.kind.title()} authority: **{check.status.title()}** — "
                     f"{sourced(cg_state, info_src, 'CoinGecko token info')} vs "
                     f"{sourced(rpc_state, rpc_src, rpc_label)}.")


def report(data, mode):
    mint, token, info = data["mint"], data["token"], data["info"]
    token_src = source_link(mode, "token", mint, "token_data")
    info_src = source_link(mode, "token", mint, "token_info")
    pool_attrs = lambda p: p.raw["attributes"]
    token_name = token.get("name") or info.get("name")
    title = "Token memo" + (f" · {text(token_name)}" if token_name else "")
    lines = heading(f"PoolScout · {title}", mode)
    lines += [f"Solana mint: {link(mint, token_src)}", "", "## Price and liquidity", "",
              f"- Token price: {sourced(raw_usd(token.get('price_usd')), token_src)}",
              f"- Total indexed reserve: {sourced(raw_usd(token.get('total_reserve_in_usd')), token_src)}"]
    h, main = data["history"], data["main"]
    if h and main:
        hsrc = source_link(mode, "pool", main.address, "pool_ohlcv")
        low = sourced(usd(h["low"]), hsrc)
        high = sourced(usd(h["high"]), hsrc)
        dates = sourced(f"{h['first'].isoformat()} to {h['last'].isoformat()} UTC", hsrc)
        candles = sourced(str(h["candles"]), hsrc)
        lines += [f"- Recent USD range in the reference pool: {low} to {high}.",
                  f"- Returned daily candles: {candles}, dated {dates}. "
                  "The latest candle may be in progress; days without trades can be absent."]
    else:
        lines += [f"- Recent USD range: {ABSENT}"]
    lines += ["", "### Major pools (first result page, ranked by available reserve)", ""]
    for p in data["pools"]:
        src = source_link(mode, "pool", p.address, "token_pools")
        a = pool_attrs(p)
        reserve = sourced(raw_usd(a.get("reserve_in_usd")), src)
        volume = sourced(raw_usd(get(a, "volume_usd", "h24")), src)
        lines.append(f"- {link(text(p.name), src)}: reserve {reserve}; rolling-day volume {volume}.")
    if not data["pools"]:
        lines.append(f"- {ABSENT}")
    if mode == "live" and "pool_prices" in data:
        show_pool_price_comparison(lines, data["pool_prices"], mode, token_src)

    n, share, stamp, holder_source = data["holders"]
    holding_src = source_link(mode, "token", mint, holder_source)
    concentration = sourced(percent(share), holding_src)
    lines += ["", "## Holder concentration", "",
              f"- Holder count: {sourced(quantity(n), info_src)}",
              f"- Top-ten holder share of supply: {concentration}",
              f"- Concentration snapshot updated: {sourced(fmt_time(stamp), holding_src)}",
              "- Provider holder rows may include pools, custodians or other program accounts."]

    lines += ["", "## Security flags", ""]
    if mode == "live" and "authority_checks" in data:
        show_authority_checks(lines, data["authority_checks"], info_src, source_link(mode, "rpc", mint))
    else:
        for a in data["authorities"]:
            state = a.state if a.state != "unknown" else ABSENT
            lines.append(f"- {a.kind.title()} authority: **{state}** ({link(a.origin, a.evidence)})")
    honeypot = info.get("is_honeypot")
    if honeypot is True or honeypot == "yes":
        status = "flagged"
    elif honeypot is False or honeypot == "no":
        status = "no flag reported"
    else:
        status = ABSENT
    lines += [f"- Provider honeypot field: {sourced(status, info_src)} (coverage varies).",
              "- Token extensions, contract behavior and controllable liquidity are outside this check."]

    lines += ["", "## Same-category comparison", "",
              "Peers share a CoinGecko/GeckoTerminal category ID and appear as a base token in the recent-pool "
              "sample. Compare pool-level reserve and rolling-day volume, not token-wide totals.", ""]
    if main:
        a = pool_attrs(main)
        main_src = source_link(mode, "pool", main.address, "token_pools")
        reserve = sourced(raw_usd(a.get("reserve_in_usd")), main_src)
        volume = sourced(raw_usd(get(a, "volume_usd", "h24")), main_src)
        lines.append(f"- Subject reference pool: reserve {reserve}; rolling-day volume {volume}.")
    if not data["peers"]:
        lines.append(f"- Verified same-category peers in this sample: {ABSENT}")
    for peer, symbol, common, pool, liq, v24 in data["peers"]:
        peer_src = source_link(mode, "token", peer, "token_info")
        pool_src = source_link(mode, "pool", pool, "new_pools")
        nm = link(text(symbol, peer), peer_src)
        categories = ", ".join(text(c) for c in common)
        lines.append(f"- {nm} ({categories}): reserve {sourced(usd(liq), pool_src)}; "
                     f"rolling-day volume {sourced(usd(v24), pool_src)}.")
    return finish(lines, data["notes"])
