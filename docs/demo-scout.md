# PoolScout · Solana new-pool scout

**OFFLINE DEMO — synthetic fixtures only.** Links point to sample JSON.

Market response: 2026-12-03 12:00:00 UTC · [latest-pools source](../poolscout/fixtures/new_pools.json)
Scanned **4** of **4** usable first-page pools (0 duplicate or malformed rows omitted).
**1 PASS · 3 FLAGGED**

## Flagged pools

### FLAGGED · [Wrapped SOL / Comet](../poolscout/fixtures/new_pools.json) — 100/100

- Reserve $16,000.00; 1h volume $68,500.00; 1h buys/sells 75/3; 5m / 1h move -31.20% / -64.50% ([pool evidence](../poolscout/fixtures/new_pools.json))
- Created: 2026-12-03 11:51:00 UTC ([source](../poolscout/fixtures/new_pools.json))
- Mint authority for `7WLd81WUV2e9UFAL9E7Yd9YEyPafwWZ74NasZe8pka1q`: revoked ([Solana RPC, slot 412345678](../poolscout/fixtures/rpc.json))
- Freeze authority for `7WLd81WUV2e9UFAL9E7Yd9YEyPafwWZ74NasZe8pka1q`: active ([Solana RPC, slot 412345678](../poolscout/fixtures/rpc.json))
- Thin reserve: $16,000.00 < $25,000 — +25 ([evidence](../poolscout/fixtures/new_pools.json))
- Young pool: 9.00 min < 30 min — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- One-sided 1h activity: sells 3.85% (buys 75, sells 3); guardrail ≤ 10.00% or ≥ 90.00% — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- High 1h turnover: $68,500.00 volume / $16,000.00 reserve = 4.28× > 3× — +15 ([evidence](../poolscout/fixtures/new_pools.json))
- Price shock: 5m -31.20% (absolute ≥ 25%); 1h -64.50% (absolute ≥ 60%) — +20 ([evidence](../poolscout/fixtures/new_pools.json))
- Freeze authority: active for `7WLd81WUV2e9UFAL9E7Yd9YEyPafwWZ74NasZe8pka1q` (Solana RPC, slot 412345678) — +25 ([evidence](../poolscout/fixtures/rpc.json))

### FLAGGED · [Beacon / Needle](../poolscout/fixtures/new_pools.json) — 60/100

- Reserve $46,000.00; 1h volume $2,600.00; 1h buys/sells 3/4; 5m / 1h move -9.40% / -62.00% ([pool evidence](../poolscout/fixtures/new_pools.json))
- Created: 2026-12-02 21:40:00 UTC ([source](../poolscout/fixtures/new_pools.json))
- Mint authority for `FPf9hUHfHBZbxWbnod3akUA9L9kEGJvfYL6CsHYZADQ3`: revoked ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- Freeze authority for `FPf9hUHfHBZbxWbnod3akUA9L9kEGJvfYL6CsHYZADQ3`: revoked ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- Mint authority for `BQUabAM1yFfPQ5Zv1AvyzbBizTFm9MKZK2dUMsiK6f44`: active ([Solana RPC, slot 412345678](../poolscout/fixtures/rpc.json))
- Freeze authority for `BQUabAM1yFfPQ5Zv1AvyzbBizTFm9MKZK2dUMsiK6f44`: revoked ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- Low 1h activity: 7 trades (buys 3, sells 4) < 10 — +10 ([evidence](../poolscout/fixtures/new_pools.json))
- Price shock: 1h -62.00% (absolute ≥ 60%) — +20 ([evidence](../poolscout/fixtures/new_pools.json))
- Mint authority: active for `BQUabAM1yFfPQ5Zv1AvyzbBizTFm9MKZK2dUMsiK6f44` (Solana RPC, slot 412345678) — +30 ([evidence](../poolscout/fixtures/rpc.json))

### FLAGGED · [Hush / USDC](../poolscout/fixtures/new_pools.json) — 25/100

- Reserve Data unavailable / 数据不可用; 1h volume Data unavailable / 数据不可用; 1h buys/sells 26/19; 5m / 1h move Data unavailable / 数据不可用 / 5.60% ([pool evidence](../poolscout/fixtures/new_pools.json))
- Created: 2026-12-03 10:41:00 UTC ([source](../poolscout/fixtures/new_pools.json))
- Mint authority for `6G7ZceahSffpVN9oxkEDT6cVtwF9u5x53fW9AFubUD9z`: Data unavailable / 数据不可用 ([Solana RPC](../poolscout/fixtures/rpc.json))
- Freeze authority for `6G7ZceahSffpVN9oxkEDT6cVtwF9u5x53fW9AFubUD9z`: revoked ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- Data unavailable / 数据不可用: USD reserve, 1h USD volume, 5m price change — +10 ([evidence](../poolscout/fixtures/new_pools.json))
- Mint authority: Data unavailable / 数据不可用 for `6G7ZceahSffpVN9oxkEDT6cVtwF9u5x53fW9AFubUD9z` (Solana RPC) — +15 ([evidence](../poolscout/fixtures/rpc.json))

## Passed pools

### PASS · [Orbit / USDC](../poolscout/fixtures/new_pools.json) — 0/100

- Reserve $82,000.00; 1h volume $21,400.00; 1h buys/sells 44/38; 5m / 1h move -2.40% / 7.90% ([pool evidence](../poolscout/fixtures/new_pools.json))
- Created: 2026-12-03 08:45:00 UTC ([source](../poolscout/fixtures/new_pools.json))
- Mint authority for `FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ`: revoked ([Solana RPC, slot 412345678](../poolscout/fixtures/rpc.json))
- Freeze authority for `FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ`: revoked ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- No configured screening rule fired.


On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com/) via [CoinGecko API](https://www.coingecko.com/en/api/). Mint verification via [Solana](https://solana.com/developers/docs/rpc/http/getaccountinfo).

Read-only triage. A pass is not a safety rating or a trade recommendation.
