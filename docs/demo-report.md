# PoolScout · Token memo · Orbit

**OFFLINE DEMO — synthetic fixtures only.** Links point to sample JSON.

Solana mint: [FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ](../poolscout/fixtures/token_data.json)

## Price and liquidity

- Token price: $0.0124 ([source](../poolscout/fixtures/token_data.json))
- Total indexed reserve: $200,000.00 ([source](../poolscout/fixtures/token_data.json))
- Recent USD range in the reference pool: $0.0082 ([source](../poolscout/fixtures/pool_ohlcv.json)) to $0.0156 ([source](../poolscout/fixtures/pool_ohlcv.json)).
- Returned daily candles: 7 ([source](../poolscout/fixtures/pool_ohlcv.json)), dated 2026-11-27 to 2026-12-03 UTC ([source](../poolscout/fixtures/pool_ohlcv.json)). The latest candle may be in progress; days without trades can be absent.

### Major pools (first result page, ranked by available reserve)

- [Orbit / Wrapped SOL](../poolscout/fixtures/token_pools.json): reserve $118,000.00 ([source](../poolscout/fixtures/token_pools.json)); rolling-day volume $133,000.00 ([source](../poolscout/fixtures/token_pools.json)).
- [Orbit / USDC](../poolscout/fixtures/token_pools.json): reserve $82,000.00 ([source](../poolscout/fixtures/token_pools.json)); rolling-day volume $87,000.00 ([source](../poolscout/fixtures/token_pools.json)).

## Holder concentration

- Holder count: 1,284 ([source](../poolscout/fixtures/token_info.json))
- Top-ten holder share of supply: 27.40% ([source](../poolscout/fixtures/token_info.json))
- Concentration snapshot updated: 2026-12-03 11:34:00 UTC ([source](../poolscout/fixtures/token_info.json))
- Provider holder rows may include pools, custodians or other program accounts.

## Security flags

- Mint authority: **revoked** ([Solana RPC, slot 412345678](../poolscout/fixtures/rpc.json))
- Freeze authority: **revoked** ([CoinGecko token info](../poolscout/fixtures/token_info.json))
- Provider honeypot field: Data unavailable / 数据不可用 ([source](../poolscout/fixtures/token_info.json)) (coverage varies).
- Token extensions, contract behavior and controllable liquidity are outside this check.

## Same-category comparison

Peers share a CoinGecko/GeckoTerminal category ID and appear as a base token in the recent-pool sample. Compare pool-level reserve and rolling-day volume, not token-wide totals.

- Subject reference pool: reserve $118,000.00 ([source](../poolscout/fixtures/token_pools.json)); rolling-day volume $133,000.00 ([source](../poolscout/fixtures/token_pools.json)).
- [BEACON](../poolscout/fixtures/token_info.json) (pump-fun): reserve $46,000.00 ([source](../poolscout/fixtures/new_pools.json)); rolling-day volume $29,000.00 ([source](../poolscout/fixtures/new_pools.json)).

On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com/) via [CoinGecko API](https://www.coingecko.com/en/api/). Mint verification via [Solana](https://solana.com/developers/docs/rpc/http/getaccountinfo).

Read-only triage. A pass is not a safety rating or a trade recommendation.
