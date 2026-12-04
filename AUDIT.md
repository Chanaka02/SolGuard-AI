# SolGuard AI audit and development roadmap

4 December 2026 · v0.1.0 baseline and first Phase 2 changes

## Verified implementation

| Area | Current status |
|---|---|
| Wallet collection | FastAPI accepts a 32-byte base58 public address. The collector reads native SOL, both SPL token account programs, mint and freeze authority, delegate allowance, and recent signatures. Mainnet identity and the three balance calls passed against the public RPC using a known public probe address. |
| Market and exit valuation | Live checks passed for CoinGecko SOL and USDC market data, USDC holder distribution, SOL pools and trades, and a keyless Jupiter SOL-to-USDC quote. A live treasury scan passed the paired quote and evidence checks. |
| Risk and investigation | Seven deterministic signals have evidence IDs. Rules or optional Gemini choose a bounded set of pool, trade, and transaction tools. Transaction details classify supported transfers and Jupiter swaps from wallet and instruction evidence. Liquidity-drop reports show asset and time overlap. Delegate attribution and multi-step hypothesis testing are pending. |
| Monitoring and alerts | A single worker polls a three-wallet watchlist. SQLite persists the latest live report per wallet. Two scheduled treasury observations passed on live providers. Telegram alerts compare newly triggered flags against the previous report. Alert delivery and provider-limit behavior still need live acceptance. |
| Dashboard and demo | The static dashboard displays valuation coverage, risk flags, evidence, and signatures. The synthetic route has its own fixture and label. A local Uvicorn HTTP smoke check returned the dashboard, JavaScript, health endpoint, and synthetic report. Browser rendering has a separate acceptance step. |
| Release | README, credential-free `.env.example`, linked CoinGecko attribution, Dockerfile, and Compose file exist. Compose configuration passed inspection with a warning about the Windows Docker config file. The container build, hosted application, repository history, screenshots, and video remain unverified or outstanding. This folder has no `.git` directory. |

The baseline suite passed all 10 tests. After Phase 2 changes, all 14 tests passed and `node --check` passed. The pytest runs emitted a Starlette deprecation warning about its HTTPX `TestClient` integration. Live checks passed against Solana RPC, Jupiter in keyless mode, CoinGecko with the configured Analyst key, and the configured Gemini planner.

On 4 December 2026, the local dashboard API scanned the published Marinade DAO treasury address. The configured asset cap allowed 8 of 14 assets to be scanned. One asset had a price and a paired Jupiter quote, and the evidence references resolved. The report displayed missing provider data and the asset cap, used the Gemini planner, and matched the report returned from SQLite. [Marinade treasury addresses](https://docs.marinade.finance/the-mnde-token/#mnde-allocations-treasury-status)

On 5 December 2026, the scheduled worker advanced the treasury's saved observation after 311 seconds against live providers. A separate live scan returned 10 signatures and three decoded transactions with matching stored evidence. Both checks exposed a Windows file-handle issue during temporary database cleanup. SQLite connections now close after each operation, and a regression test verifies commit, rollback, and file release. [Solana getTransaction](https://solana.com/developers/docs/rpc/http/gettransaction)

Mainnet RPC validation classified a successful SOL transfer and a documented Jupiter route. A mixed transaction with a different swap program remained unknown. Offline replay verified that liquidity-drop windows link only decoded, successful activity involving the affected asset inside the two observation timestamps. [Verified Jupiter route](https://solscan.io/tx/2eKrVac55UHENyAoEQ7GQdmhz5gVDaGVsWVNPmmjkt1LPpu6iJb1TPcshiDn9qR23L3Ysz3rW7ppSWHxVxUvbsyB)

## Findings and fixes

| Priority | Finding | Status |
|---|---|---|
| P0 | The app trusted the configured RPC cluster and could combine devnet holdings with mainnet prices. | Fixed. The scan checks the mainnet genesis hash before collecting balances. [Solana getGenesisHash](https://solana.com/docs/rpc/http/getgenesishash) |
| P0 | A total CoinGecko request failure could overwrite an existing report. Missing portfolio values also appeared as zero in the API. | Fixed for total market request failure. Asset fields and empty-coverage totals now use null. Partial observations still replace the latest report and can erase a prior per-token liquidity baseline. |
| P0 | Held USDC was credited to Jupiter. The collector also accepted a positive output without confirming the returned mints and full input amount. | Fixed. Cash and routed quotes carry distinct provenance. Quote-only responses must match the request and contain positive output. [Jupiter order contract](https://developers.jup.ag/docs/api-reference/swap/order) |
| P1 | A decline in USD-denominated token reserves can result from token repricing, pool withdrawals, or both. | Open. The dashboard now labels the measure as token reserves. Add pool-level evidence and token-denominated reserve changes before attributing a cause. [CoinGecko token data](https://docs.coingecko.com/reference/token-data-contract-address) |
| P1 | Frozen accounts, Token-2022 transfer restrictions, shared slippage, and the native SOL fee reserve can make an indicative exit estimate unachievable. | Open. Surface known transfer restrictions and distinguish quote availability from wallet-specific ability to exit. |
| P1 | A temporary failure or asset cap can hide a previously observed flag. The next successful check can re-alert, and failed Telegram sends are lost after saving the report. | Open. Persist observation and incident state with alert delivery tracking. |
| P2 | Invalid numeric configuration can stop the monitor or make scans fail. The signature timeline is only collected when the investigation selects it. | Open. Validate configuration at startup and give the timeline its own explicit collection status. |

## Security and deployment concerns

- Keep live scanning private behind authenticated HTTPS. The current loopback guard and Basic credentials suit a single operator. Public access needs a fixture-only deployment or explicit scan limits and abuse controls. The scan lock limits simultaneous work while repeated requests can still exhaust API budgets.
- Persisted reports and the watchlist reveal which public wallets the operator follows. Limit access to SQLite and define retention before allowing multiple users. Use a separate fixture dataset for the public demo.
- Provider credentials stay server-side, and sanitized scan errors omit request URLs. Telegram tokens and some custom RPC credentials can appear in URLs, so keep verbose request logging disabled. Scan the working tree and Git history for secrets before publishing.
- The code path reads chain data, obtains unsigned estimates, and renders provider text via `textContent`. Keep the same boundaries when adding transaction decoding and model-selected follow-up tools.

## Configuration and acceptance

| Setting or input | Required for |
|---|---|
| `COINGECKO_API_KEY` | Required for live market and wallet scans. Add the existing Analyst key to the local `.env`. Builder Kit access runs through 31 December 2026. [Long Tail Builder Kit](https://faint-thicket-5vqq.here.now/index.html) |
| Public mainnet wallet address | Required for full wallet verification. Choose a wallet with SOL or another routable token for a measurable exit quote. |
| `SOLANA_RPC_URL` | The default public mainnet RPC passed the probe. Use a dedicated mainnet URL if public throttling affects the live demo or monitor. [Solana public RPC limits](https://solana.com/developers/docs/references/clusters) |
| `JUPITER_API_KEY` | Optional. Keyless mode passed the probe. A free key raises the limit for repeat scans. [Jupiter API setup](https://developers.jup.ag/docs/portal/setup) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional. Rules are available immediately. Verify the selected model and quota on the account before claiming live model use. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Optional. Required together for delivery. Start the bot from the target chat and verify receipt during alert acceptance. [Telegram Bot API](https://core.telegram.org/bots/api) |
| `APP_PASSWORD`, HTTPS, persistent storage | Required for a remote private live instance. Set the password through the hosting environment and persist the SQLite data directory. |

Follow the [Windows live validation steps](README.md#live-integration-check-windows-powershell) for the local setup, a provider check, a wallet check, and a saved-report check in the dashboard.

## Prioritized roadmap

1. **Finish live alert acceptance.** Verify optional Telegram delivery when configured. Live scans, report persistence and scheduled refresh have been verified.
2. **Build one complete investigation.** Persist timestamped observations and incident transitions. Parse recent Solana transactions into signer and account roles, token and SOL deltas, and instruction evidence. Correlate large trades, changes in concentration, and liquidity events with the incident window. Record which findings are directly observed and which causes remain unknown.
3. **Make the agent explain its evidence.** Let it select constrained follow-up checks, test alternative causes, and validate every cited evidence ID. Add exportable incident reports, repeatable fixture replays, and delivery tracking for Telegram. Keep financial calculations deterministic.
4. **Harden the release.** Add per-wallet configuration, provider budgets and cooldowns, startup validation, a privacy review, and a bounded public demo. Verify persistent storage and worker uptime in the chosen deployment.
5. **Package the submission.** Publish the secret-scanned GitHub repo and a working live application. Include the setup, CoinGecko and Solana usage, linked attribution, and two to four app screenshots or GIFs. Record a demo of up to three minutes. The organizer lists a 1–15 December build window. [Superteam Long Tail](https://superteam.fun/earn/hackathon/long-tail) · [CoinGecko attribution guide](https://brand.coingecko.com/resources/attribution-guide)
