# Feature specification

## Goal and actors
Retail Solana holder or small treasury operator needs to understand whether quoted token balances can be converted at near-reference prices and why risk indicators changed. A single operator manages up to three public wallet addresses. No account linking or custody is required.

## Functional requirements and acceptance criteria
| ID | Requirement | Acceptance |
|---|---|---|
| FR-01 | Scan wallet | Valid 32-byte base58 public key; retrieve native SOL, SPL and Token-2022 accounts; aggregate positive balances by mint. Invalid address rejected. |
| FR-02 | Reference valuation | CoinGecko token price and total reserves; quantities from raw amounts/decimals; missing prices never zero-filled; coverage visible. |
| FR-03 | Indicative exit | Jupiter quote to USDC per non-USDC position, converted using the CoinGecko USDC USD price. Held USDC uses that same price directly. Missing quotes are null and comparisons use paired values. No signing. |
| FR-04 | Risk policy | 7 explainable flags with evidence IDs; capped score 100; missing checks explicit; no fraud probability. |
| FR-05 | Investigation | For highest-scoring flagged asset, planner selects allowlisted pool/trade/signature checks. Gemini optional, deterministic fallback explicit. No free-form financial assertions. |
| FR-06 | Evidence ledger | Every flag links via evidence IDs to extracted observations, source link and UTC retrieval time. |
| FR-07 | Monitoring | Persist watchlist and latest report; run periodic scans while service runs; compare previous observed liquidity; optional Telegram on newly triggered flags. |
| FR-08 | Demo | Synthetic fixture only, visibly labeled, no outbound calls or persistence. |
| FR-09 | Dashboard | Show known value, quoted subset, valuation gap, coverage, flags, evidence and transaction signature timeline. While a live scan runs, show elapsed time and make the selected wallet's latest saved report available. Show an actionable message when the browser request fails or times out. |
| FR-10 | Forensic depth | Show bounded Solana RPC transaction details, classify supported transfers and Jupiter swaps from observed evidence, and correlate activity with a liquidity-drop observation window. Delegate attribution remains future work. |
| FR-11 | Agent reasoning (next) | Model selects follow-up based on returned evidence, tests competing hypotheses, and returns validated evidence IDs and explicit unknowns. |
| FR-12 | Persistent incident history (next) | Append-only scan and event history, retention policy, exportable evidence bundle, alert delivery retry. |
| FR-13 | Configuration (next) | Per-wallet configurable thresholds, monitoring schedule, and exclusions for known assets. |
| FR-14 | Live integration check | A credential-safe local command verifies the configured Solana mainnet RPC, CoinGecko market data and investigation endpoints, and a read-only Jupiter route. The terminal shows which check is running before waiting for a provider. A supplied public wallet exercises the scan pipeline and reports coverage. It excludes storage and Telegram delivery. Missing configuration and failed checks are visible and produce a nonzero exit code. |

## Live integration acceptance

- The selected RPC must return the mainnet genesis hash before wallet balances are combined with mainnet market data. A different cluster fails the scan.
- A Jupiter response must match the requested input mint, full raw input amount and USDC output mint and have positive raw output. The request omits the taker. Already-held USDC uses the CoinGecko USDC price and is identified as a cash position in the evidence.
- Unavailable asset values and totals with no usable coverage are null. A healthy scan of an empty wallet reports zero known value. An unsuccessful Solana wallet read or a scan where every CoinGecko market request fails preserves the previous report. Partial provider failures remain visible in successful reports.
- Live acceptance requires actual provider responses and a scan of a public mainnet wallet with priced assets, a usable swap quote and resolvable evidence references. Verify saved report retrieval separately in the running app.

## Transaction forensics acceptance

- When the investigation selects the transaction tool, retain up to 10 recent signatures and attempt detailed reads for the newest three. Each decoded entry links to the corresponding stored detail evidence and explorer transaction.
- Preserve raw integer deltas in decimal strings. Attribute token-account changes to the wallet only when the available ownership records support it. Expose missing or incomplete balance coverage.
- A successful direct SOL or token transfer is classified only when its parsed instruction agrees with the wallet balance changes. Account for the network fee where the wallet paid it. A supported Jupiter v6 swap requires the route instruction and opposite changes in two distinct, wallet-owned route token accounts. Failed, unsupported, mixed, or insufficiently evidenced transactions are unknown.
- A liquidity-drop window runs from the previous market observation to the current one. Use the previous report time if an older report lacks a market observation timestamp. Show only decoded, successful transactions with block times inside the window and an observed change involving the flagged asset. Link to both market observations and any matching transaction details. Report the coverage of the bounded timeline and describe the link as temporal overlap.
- Missing detail responses preserve the signature timeline. Older saved reports and the synthetic demo remain readable.

## Initial risk policy
| Signal | Threshold | Points |
|---|---|---:|
| Thin liquidity | CoinGecko reserve of the token across pools < $50,000 | 30 |
| Liquidity decline | Token reserve value down >=25% vs previous live scan | 35 |
| Exit gap | >=10% reference vs indicative exit | 35 |
| Active mint authority | RPC parsed mint authority | 10 |
| Active freeze authority | RPC parsed freeze authority | 10 |
| Token account delegate | positive delegated amount | 15 |
| Concentration | CoinGecko top 10 holders >=50% | 20 |

Score capped at 100; >=60 high, >=30 elevated, otherwise limited evidence if inputs missing, otherwise low. These are illustrative policy thresholds, not empirically calibrated. Common legitimate assets may trigger them. No automatic recommendation to buy or sell.

## Nonfunctional requirements
- Mainnet only; no transaction broadcast methods. One worker; no concurrent manual scans. Default 8 assets, cap 20; monitor interval >=300 seconds, default 900; default 3 watched wallets. Manual scan limits and caching still require hardening before public use.
- Quote is indicative, independent per asset, excludes shared liquidity interactions and SOL fee reserve; token extensions, NFTs, staking and LP positions may not be fully supported. Wrapped SOL and native SOL are grouped.
- Price coverage and quote coverage reported separately; totals are partial, not entire net worth. Pool reserves are not a slippage estimate.
- API failures show unavailable data or reject failed wallet retrieval; retain last successful stored scan. No guaranteed freshness or notification delivery. Free provider access subject to rate limits.
- Wallet addresses are public but monitoring preferences are sensitive: private single-user service; remote use requires HTTPS and authentication. No logging secrets.

## Definition of done (competition)
Live scan with user's Analyst key; live RPC and Jupiter quote verified; Gemini tool selection verified or fallback shown; monitor detects change with repeatable replay and genuine live scan; forensic expansion and evidence export; two to four screenshots or GIFs from the running app; public repository with README, .env.example and attribution; working live application; demo video of up to three minutes. Review API access before Dec 31, 2026.
