# PoolScout · Daily brief

**OFFLINE DEMO — synthetic fixtures only.** Links point to sample JSON.

UTC day: **2026-12-03** · scout run for this brief
Market response: 2026-12-03 12:00:00 UTC · [latest-pools source](../poolscout/fixtures/new_pools.json)
**New today: 3** in this screened sample (1 PASS · 2 FLAGGED) · creation time unavailable: 0.
**Latest scan: 4 screened · 1 PASS · 3 FLAGGED**
Counts describe the screened subset of the latest-pools page, not network-wide launches.
The pass/flag totals include all pools in that scan, even if created on earlier days.

## Flagged pools

### FLAGGED · [Wrapped SOL / Comet](../poolscout/fixtures/new_pools.json) — 100/100

- Thin reserve: $16,000.00 < $25,000 — +25 ([evidence](../poolscout/fixtures/new_pools.json))
- Young pool: 9.00 min < 30 min — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- One-sided 1h activity: sells 3.85% (buys 75, sells 3); guardrail ≤ 10.00% or ≥ 90.00% — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- High 1h turnover: $68,500.00 volume / $16,000.00 reserve = 4.28× > 3× — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- Price shock: 5m -31.20% (absolute ≥ 25%); 1h -64.50% (absolute ≥ 60%) — +20 ([evidence](../poolscout/fixtures/new_pools.json))
- Freeze authority: active for `7WLd81WUV2e9UFAL9E7Yd9YEyPafwWZ74NasZe8pka1q` (Solana RPC, slot 412345678) — +25 ([evidence](../poolscout/fixtures/rpc.json))

### FLAGGED · [Beacon / Needle](../poolscout/fixtures/new_pools.json) — 60/100

- Low 1h activity: 7 trades (buys 3, sells 4) < 10 — +10 ([evidence](../poolscout/fixtures/new_pools.json))
- Price shock: 1h -62.00% (absolute ≥ 60%) — +20 ([evidence](../poolscout/fixtures/new_pools.json))
- Mint authority: active for `BQUabAM1yFfPQ5Zv1AvyzbBizTFm9MKZK2dUMsiK6f44` (Solana RPC, slot 412345678) — +30 ([evidence](../poolscout/fixtures/rpc.json))

### FLAGGED · [Hush / USDC](../poolscout/fixtures/new_pools.json) — 25/100

- Data unavailable / 数据不可用: USD reserve, 1h USD volume, 5m price change — +10 ([evidence](../poolscout/fixtures/new_pools.json))
- Mint authority: Data unavailable / 数据不可用 for `6G7ZceahSffpVN9oxkEDT6cVtwF9u5x53fW9AFubUD9z` (Solana RPC) — +15 ([evidence](../poolscout/fixtures/rpc.json))

## Passed pools

### PASS · [Orbit / USDC](../poolscout/fixtures/new_pools.json) — 0/100

- No configured screening rule fired.


On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com/) via [CoinGecko API](https://www.coingecko.com/en/api/). Mint verification via [Solana](https://solana.com/developers/docs/rpc/http/getaccountinfo).

Read-only triage. A pass is not a safety rating or a trade recommendation.
