# PoolScout — live research update · 2026-12-03

Base: `d2d2245ce177ed52c6c97902e991640d8c0ddb10` of [liaowu39/poolscout](https://github.com/liaowu39/poolscout). Local delivery only.

**Submission video:** no interface, fixtures, scoring weights or demo transcript changes. All three transcripts matched the baseline; all four original test modules were retained unchanged.

| File | Purpose |
| --- | --- |
| `poolscout/client.py` | Paced, single-retry reads for transient transport errors, truncated bodies and selected upstream status codes; persist applicable cooldowns. Bound response size and check elapsed time between chunks. Strict JSON decoding and safe Unicode serialization. |
| `poolscout/config.py` | Separate feed vs optional lookup timeouts, set backoff and wait budget. |
| `poolscout/domain.py` | Normalize parseable timestamps to UTC; treat UTC overflow and extreme numeric input as unavailable. |
| `poolscout/service.py` | Derive source-aligned base/quote prices and first-page dispersion; reuse one finalized RPC observation per mint when verifying both authority fields. |
| `poolscout/render.py` | Live-only compact quote evidence, agreement/conflict/unavailable and rule point totals including the cap. |
| `README.md` | Separate offline and live routes; working Pro prompts, real USDC command, score walkthrough, failure recovery and coverage limits. |
| `docs/live-usdc.md` | Dated live memo for judges; distinct from the immutable demo fixtures. |
| `tests/test_transport_resilience.py` | Timers, retries, provider isolation, malformed, incomplete and slow responses; mocked transport, no credits. |
| `tests/test_research_signals.py` | Correct mint/quote side, missing and conflicting evidence, capped quote display, score cap and RPC reuse. |
| `tests/test_demo_contract.py` | Guard submitted transcripts and edge-case number/date parsing. |
| `CHANGELOG.md` | Change rationale, scope decisions, validation, and update/rollback instructions. |

## Verification

- Baseline: 34 passing tests. Updated: **59/59** on CPython 3.11.9, 3.14.4 and 3.15.2. `python -B -m unittest discover -s tests -q`.
- Authenticated live scout, USDC report and saved brief all exited 0. [Captured USDC memo](docs/live-usdc.md) includes sources. Across the checks the RPC verification exercised both successful agreement and unavailable-on-connection-failure. Actual 429 behavior is covered using deterministic simulated provider responses; no deliberate rate limiting of a real service.
- No new package dependency. No new CoinGecko endpoint or extra market request for price comparison. Live report adds at most one logical finalized RPC lookup per mint (transient failures may trigger a retry). Program reads the CoinGecko key only from the environment.
- Quote dispersion is the first-page maximum minus minimum divided by minimum; the pool quotes may come from different trade times. Compare source pools; no execution, oracle or arbitrage claim. No trending feed or wallet-level holder matching: neither solves the evidence problem for the reviewed mint. Mint/freeze authority checks do not cover Token-2022 extensions.
- The live cooldown is shared across sequential CLI runs using the same cache. Concurrent processes have no shared request lock. Socket timeouts, body-progress checks and retry counts bound individual operations; no total wall-clock deadline is promised for DNS, headers, OS scheduling or the whole report.

## Apply or revert

Check the current GitHub HEAD before updating. If it matches the base above, copy the changed files into a clean branch, review the diff and run tests. If the branch has advanced, merge the changes instead of replacing the directory. No commit, push or submission update was made here. To roll back a published update, revert its commit; the baseline release and its fixtures remain available.
