"""Central policy knobs; these heuristics are deliberately conservative."""
from dataclasses import dataclass
from decimal import Decimal

PRO = "https://pro-api.coingecko.com/api/v3"
PUBLIC = "https://api.coingecko.com/api/v3"
RPC = "https://api.mainnet-beta.solana.com"
NETWORK = "/onchain/networks/solana"
NEW_POOLS = f"{NETWORK}/new_pools"
TOKENS = f"{NETWORK}/tokens"
POOLS = f"{NETWORK}/pools"
DEMO_AT = "2026-12-03T12:00:00Z"

# Routing anchors are skipped only when the other side is a non-anchor mint.
ANCHORS = frozenset({
    "So11111111111111111111111111111111111111112",  # Wrapped SOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
})


@dataclass(frozen=True)
class Policy:
    liquidity_usd: int = 25_000      # Thin depth increases price impact.
    minimum_age_min: int = 30       # Give new launches time to form a market.
    minimum_hour_trades: int = 10   # Weak activity makes observed prices fragile.
    imbalance_sample_min: int = 20  # Suppress imbalance alarms on tiny samples.
    sell_share_min: Decimal = Decimal("0.10")  # A strongly one-sided tape merits review.
    sell_share_max: Decimal = Decimal("0.90")
    hour_turnover_max: int = 3      # Volume relative to present reserve, not a fraud verdict.
    abs_m5_move_pct: int = 25       # Fast price movement can make the quote stale.
    abs_h1_move_pct: int = 60       # Catch large moves that build over an hour.


POLICY = Policy()
POINTS = {
    "thin": 25, "young": 15, "quiet": 10, "imbalance": 15,
    "turnover": 15, "price_move": 20, "mint": 30, "freeze": 25,
    "missing_market": 10, "missing_authority": 15,
}
DEFAULT_LIMIT = 10
MAX_LIMIT = 20  # One latest-pools page.
PEER_CANDIDATES = 6
PEER_RESULTS = 3
HISTORY_DAYS = 7
REQUEST_GAP = 2.1  # Seconds between request starts per host in this process.
HTTP_TIMEOUT = 10  # Feed socket timeout per attempt.
DETAIL_HTTP_TIMEOUT = 4  # Enrichment/RPC socket timeout per attempt.
RETRY_DELAY = 0.5  # Pacing may impose a longer minimum between starts.
MAX_RETRY_WAIT = 5  # Longer provider cooldowns are reported, not slept through.
RATE_LIMIT_FALLBACK = 60  # A 429 without a usable Retry-After still needs a cooldown.
MARKET_TTL = 45
DETAIL_TTL = 180
RPC_TTL = 60
