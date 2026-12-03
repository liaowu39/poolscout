# PoolScout

PoolScout is a read-only CLI agent that screens newly indexed Solana DEX pools with CoinGecko data, explains why each pool passed or was flagged, and turns the latest scan into a daily brief.

Built for [Long Tail: AI Agents with CoinGecko Data](https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/).

| Command | What you get |
| --- | --- |
| `scout` | A pass/flag list with the observed reserves, trading activity, price moves and authority evidence behind each finding. |
| `report <mint>` | A Markdown diligence memo with a USD price, available daily price range, leading pools, holder concentration, authority status and category peers. |
| `brief` | A Markdown digest with today's UTC launch count and the latest scan's pass/flag counts and reasons. |

## Quick start: no key, no internet

Download or clone the repository, then open a terminal in the folder containing `poolscout/`. Install **Python 3.11 or newer**. PoolScout uses only the Python standard library (`urllib` for HTTP); there is no `pip install` step, wallet connection, or model API key. Use `python3` if that's how Python is installed on your machine.

```sh
python --version
python -m poolscout scout --demo
python -m poolscout report FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ --demo
python -m poolscout brief --demo
python -m unittest discover -s tests -v
```

Each demo command can run independently. `--demo` replays **synthetic, API-shaped fixtures** at a fixed UTC time without contacting a provider or writing a runtime snapshot. The example mint is a fixture ID; use a real Solana mint in live mode.

### What the demo shows

Synthetic demo data; live on-chain data is powered by the [CoinGecko API](https://www.coingecko.com/en/api/) and shown with [GeckoTerminal](https://www.geckoterminal.com/) evidence links.

**`scout` · a clean pass, a concrete warning, and missing evidence**  
[Full Markdown output](docs/demo-scout.md)

> **1 PASS · 3 FLAGGED**  
> FLAGGED · [Wrapped SOL / Comet](poolscout/fixtures/new_pools.json) — 100/100  
> Thin reserve: `$16,000.00 < $25,000` — +25 ([evidence](poolscout/fixtures/new_pools.json))

![Demo scout showing pool risk scores and cited evidence](docs/demo-scout.png)

**`report` · asset price, range and holder concentration**  
[Full Markdown output](docs/demo-report.md)

> Token price: `$0.0124` ([source](poolscout/fixtures/token_data.json))  
> Recent USD range in the reference pool: `$0.0082` ([source](poolscout/fixtures/pool_ohlcv.json)) to `$0.0156` ([source](poolscout/fixtures/pool_ohlcv.json)).  
> Top-ten holder share of supply: 27.40% ([source](poolscout/fixtures/token_info.json))

![Demo report showing Orbit price, range, authorities and holder concentration](docs/demo-report.png)

**`brief` · today's UTC slice of the latest scan**  
[Full Markdown output](docs/demo-brief.md)

> **New today: 3** in this screened sample (1 PASS · 2 FLAGGED) · creation time unavailable: 0.  
> **Latest scan: 4 screened · 1 PASS · 3 FLAGGED**

![Demo brief showing today's reviewed, passed and flagged pools](docs/demo-brief.png)

[Demo recording checklist](docs/DEMO-VIDEO.md)

## Live setup

PoolScout reads the **process environment** only. [`.env.example`](.env.example) lists the variable names; a `.env` file is not loaded or executed. Supply values through your shell or a trusted environment manager. Keep credentials out of command arguments, screenshots, and commits.

| Variable | Live behavior |
| --- | --- |
| `COINGECKO_API_KEY` | Secret sent in the request header when set. Default Pro base uses `x-cg-pro-api-key`; `api.coingecko.com` uses `x-cg-demo-api-key`. |
| `COINGECKO_API_BASE` | Optional HTTPS override. Leave unset for `https://pro-api.coingecko.com/api/v3`. For a CoinGecko Demo key, use `https://api.coingecko.com/api/v3`. Override only with a host you trust to receive the API key. |
| `SOLANA_RPC_URL` | Optional trusted HTTPS Solana mainnet RPC override. Default: `https://api.mainnet-beta.solana.com`. |

**Bash** (set the base line only for Demo/public; unset it for Pro):

```bash
export COINGECKO_API_BASE='https://api.coingecko.com/api/v3'
read -rsp 'CoinGecko API key: ' COINGECKO_API_KEY; printf '\n'
export COINGECKO_API_KEY
python -m poolscout scout --limit 1
```

**PowerShell** (set the base line only for Demo/public; remove it for Pro):

```powershell
$env:COINGECKO_API_BASE = 'https://api.coingecko.com/api/v3'
$key = Read-Host 'CoinGecko API key' -AsSecureString
$env:COINGECKO_API_KEY = [System.Net.NetworkCredential]::new('', $key).Password
Remove-Variable key
python -m poolscout scout --limit 1
```

For a keyless smoke run, select the public base and leave `COINGECKO_API_KEY` unset (`unset COINGECKO_API_KEY` in Bash / `Remove-Item Env:COINGECKO_API_KEY -ErrorAction SilentlyContinue` in PowerShell). That mode depends on the endpoint and provider policy. `--demo` is the fully offline mode; CoinGecko's Demo API is live. For a live memo, run `python -m poolscout report YOUR_SOLANA_MINT` with a mint from the live scan, and run `python -m poolscout brief` for the live snapshot. See CoinGecko's [Pro authentication](https://docs.coingecko.com/reference/authentication) and [Demo authentication](https://docs.coingecko.com/demo/reference/authentication) references.

Live `scout` saves its latest successful snapshot under `.poolscout-cache/` by default. Live `brief` reuses that snapshot or runs a scout when none exists. Use the same `--cache-dir` for both commands if you override the directory. Commands write Markdown to standard output.

## How CoinGecko API is used

Every call uses `/onchain/networks/solana` as the path prefix. The market data drives the scan, the memo and the saved evidence used by `brief`.

| GET path after the prefix | Purpose |
| --- | --- |
| [`/new_pools`](https://docs.coingecko.com/reference/latest-pools-network) | First page of newly indexed pools: USD reserve, creation time, buys/sells, USD volume and price moves; also the bounded candidate set for peer comparisons. |
| [`/tokens/{mint}`](https://docs.coingecko.com/reference/token-data-contract-address) | Current token price and market snapshot. |
| [`/tokens/{mint}/info`](https://docs.coingecko.com/reference/token-info-contract-address) | Token metadata, supplied mint/freeze authority states, holder summary and GeckoTerminal category IDs. |
| [`/tokens/{mint}/pools`](https://docs.coingecko.com/reference/top-pools-contract-address) | Fetch the first page by 24-hour volume and rank matching pools by reported USD reserve. |
| [`/pools/{pool}/ohlcv/day`](https://docs.coingecko.com/reference/pool-ohlcv-contract-address) | Derive the low/high from available USD daily candles for the subject mint in its leading pool over the last seven UTC calendar days, including today's partial candle if present. |
| [`/tokens/{mint}/top_holders`](https://docs.coingecko.com/reference/top-token-holders-token-address) | Optional fallback when token info lacks top-ten concentration; sum only a complete, validated top-ten set. |

Live figures link to the corresponding GeckoTerminal token or pool page. When a plan, endpoint, or field does not provide evidence, PoolScout labels it **Data unavailable / 数据不可用**. Peer comparisons use shared category IDs and recent Solana pool candidates; they are not a market-wide ranking.

## How Solana is used

All pools and mint addresses are Solana-specific. Scout resolves the base/quote relationship; it checks both sides when needed and skips wrapped SOL or USDC as a routing anchor when a non-anchor mint is present. When CoinGecko token info lacks either authority state, PoolScout calls Solana JSON-RPC [`getAccountInfo`](https://solana.com/developers/docs/rpc/http/getaccountinfo) with `jsonParsed` and `finalized`, verifies that the account is an initialized SPL Token or Token-2022 mint owned by the matching token program, then reads `mintAuthority` and `freezeAuthority`. An explicit null means revoked; absent, invalid, or unavailable evidence stays unknown. RPC findings link to Solana Explorer. No transactions, signers, wallet keys or funds are involved.

## Scoring and scope

The rules in [`poolscout/config.py`](poolscout/config.py) cover thin reserves, young pools, low or one-sided trading, unusually high volume relative to reserve, short-term price shocks, active mint/freeze authority and missing evidence. Any triggered rule yields `FLAGGED`; `PASS` means no rule fired. The score is a transparent point sum capped at 100 and used only for triage. PoolScout is a research tool, not a security audit or investment recommendation.

`scout` reviews up to the requested number of pools from one provider page (default 10, maximum 20). `brief` counts same-day UTC launches within that sample and reports pass/flag totals for both the UTC day and the entire scan. A stale live snapshot is labeled. HTTP cache entries have short lifetimes, and online requests are paced per host. A `429` stops new requests to that host for the run, and the cooldown is shared across runs using the same live cache directory. Optional data may have different refresh times or be plan-limited. Details and validation results are in [REPORT.txt](REPORT.txt).

## Attribution and license

On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com/), powered by the [CoinGecko API](https://www.coingecko.com/en/api/). Authority fallback data comes from [Solana JSON-RPC](https://solana.com/developers/docs/rpc/http/getaccountinfo). See the [CoinGecko attribution guide](https://brand.coingecko.com/resources/attribution-guide) and the [MIT license](LICENSE) for PoolScout code.
