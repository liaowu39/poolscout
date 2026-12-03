"""Validate provider fields and turn rule predicates into auditable signals."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from .config import POINTS, POLICY

ABSENT = "Data unavailable / 数据不可用"
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
PROGRAMS = {
    "spl-token": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "spl-token-2022": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
}


def get(obj: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def valid_address(s: Any) -> bool:
    """Check the decoded byte count, preserving the case of Solana addresses."""
    if not isinstance(s, str) or not 32 <= len(s) <= 44:
        return False
    value = 0
    for c in s:
        i = ALPHABET.find(c)
        if i < 0:
            return False
        value = value * 58 + i
    return (value.bit_length() + 7) // 8 + len(s) - len(s.lstrip("1")) == 32


def time_value(s: Any) -> datetime | None:
    if not isinstance(s, str):
        return None
    try:
        dt = datetime.fromisoformat(s)
        return dt.astimezone(timezone.utc) if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def number(value: Any, *, at_least=None, at_most=None) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    if isinstance(value, int) and value.bit_length() > 400:
        return None
    s = str(value)
    if len(s) > 120:
        return None
    try:
        n = Decimal(s)
    except InvalidOperation:
        return None
    if not n.is_finite() or not -60 <= n.adjusted() <= 30:
        return None
    if (at_least is not None and n < at_least) or (at_most is not None and n > at_most):
        return None
    return n


def count(value: Any) -> int | None:
    n = number(value, at_least=0)
    return int(n) if n is not None and n == n.to_integral_value() else None


def usd(n: Decimal | None) -> str:
    if n is None:
        return ABSENT
    if n == 0 or n >= 1:
        return f"${n:,.2f}"
    return f"${n:.6g}"


def percent(n: Decimal | None) -> str:
    return f"{n:.2f}%" if n is not None else ABSENT


def related_address(pool: dict, side: str) -> str | None:
    identifier = get(pool, "relationships", side, "data", "id")
    if isinstance(identifier, str) and identifier.startswith("solana_"):
        address = identifier.removeprefix("solana_")
        return address if valid_address(address) else None
    return None


def resource_attrs(obj: Any) -> dict:
    a = get(obj, "data", "attributes")
    return a if isinstance(a, dict) else {}


@dataclass(frozen=True)
class Authority:
    mint: str | None
    kind: str
    state: str  # active, revoked, or unknown
    origin: str
    evidence: str


def cg_authority(raw: Any) -> str:
    if isinstance(raw, str):
        return {"yes": "active", "no": "revoked"}.get(raw.strip().lower(), "unknown")
    return "unknown"


def rpc_authorities(result: dict) -> tuple[dict[str, str], int | None]:
    acc = get(result, "result", "value")
    data = get(acc, "data")
    program = get(data, "program")
    parsed = get(data, "parsed")
    info = get(parsed, "info")
    if (not isinstance(program, str) or program not in PROGRAMS
            or get(acc, "owner") != PROGRAMS[program] or get(acc, "executable") is not False
            or get(parsed, "type") != "mint" or get(info, "isInitialized") is not True):
        return {}, None
    slot = count(get(result, "result", "context", "slot"))
    states = {}
    for kind in ("mint", "freeze"):
        field = kind + "Authority"
        if field in info and info[field] is None:
            states[kind] = "revoked"
        elif valid_address(info.get(field)):
            states[kind] = "active"
    return states, slot


@dataclass(frozen=True)
class Signal:
    code: str
    points: int
    detail: str
    source: str  # pool address or the already validated source URL.


def market_signals(pool: dict, reference: datetime, address: str) -> list[Signal]:
    a = pool["attributes"]
    signals = []
    missing = []
    p = POLICY

    def flag(code, detail):
        signals.append(Signal(code, POINTS[code], detail, address))

    reserve = number(a.get("reserve_in_usd"), at_least=0)
    if reserve is None:
        missing.append("USD reserve")
    elif reserve < p.liquidity_usd:
        flag("thin", f"Thin reserve: {usd(reserve)} < ${p.liquidity_usd:,}")

    created = time_value(a.get("pool_created_at"))
    if created is None or created > reference:
        missing.append("pool creation time")
    else:
        age = (reference - created).total_seconds() / 60
        if age < p.minimum_age_min:
            flag("young", f"Young pool: {age:.2f} min < {p.minimum_age_min} min")

    buys = count(get(a, "transactions", "h1", "buys"))
    sells = count(get(a, "transactions", "h1", "sells"))
    if buys is None or sells is None:
        missing.append("1h buy/sell counts")
    else:
        trades = buys + sells
        if trades < p.minimum_hour_trades:
            flag("quiet", f"Low 1h activity: {trades} trades (buys {buys}, sells {sells}) < {p.minimum_hour_trades}")
        elif trades >= p.imbalance_sample_min:
            share = Decimal(sells) / trades
            if share <= p.sell_share_min or share >= p.sell_share_max:
                flag("imbalance", f"One-sided 1h activity: sells {percent(share*100)} "
                     f"(buys {buys}, sells {sells}); guardrail ≤ {percent(p.sell_share_min*100)} "
                     f"or ≥ {percent(p.sell_share_max*100)}")

    volume = number(get(a, "volume_usd", "h1"), at_least=0)
    if volume is None:
        missing.append("1h USD volume")
    elif reserve and volume > p.hour_turnover_max * reserve:
        flag("turnover", f"High 1h turnover: {usd(volume)} volume / {usd(reserve)} reserve "
             f"= {volume/reserve:.2f}× > {p.hour_turnover_max}×")

    moves = []
    for key, label, threshold in (("m5", "5m", p.abs_m5_move_pct), ("h1", "1h", p.abs_h1_move_pct)):
        change = number(get(a, "price_change_percentage", key), at_least=-100)
        if change is None:
            missing.append(f"{label} price change")
        elif abs(change) >= threshold:
            moves.append(f"{label} {change:+.2f}% (absolute ≥ {threshold}%)")
    if moves:
        flag("price_move", "Price shock: " + "; ".join(moves))
    if missing:
        flag("missing_market", f"{ABSENT}: {', '.join(missing)}")
    return signals


def authority_signals(authorities: list[Authority]) -> list[Signal]:
    signals = []
    charged = set()
    for a in authorities:
        if a.state == "revoked":
            continue
        tag = a.kind if a.state == "active" else "missing_authority"
        points = 0 if tag in charged else POINTS[tag]
        charged.add(tag)
        subject = f"`{a.mint}`" if a.mint else "unknown mint"
        state = "active" if a.state == "active" else ABSENT
        signals.append(Signal(tag, points, f"{a.kind.title()} authority: {state} for {subject} ({a.origin})", a.evidence))
    return signals
