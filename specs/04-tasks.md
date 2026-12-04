# Development tasks

## Phase 1 — initial implementation
- [x] Constitution, feature requirements, architecture and API contracts
- [x] Wallet/RPC, CoinGecko, Jupiter adapters
- [x] Risk calculations and evidence references
- [x] Optional Gemini tool planner with deterministic fallback
- [x] Dashboard and isolated synthetic demo
- [x] SQLite persistence, scheduled watchlist, optional Telegram
- [x] Local setup, Docker files, offline test suite
- [x] Live provider verification with local user-owned credentials

## Phase 2 — live integration and competitive differentiators
- [x] Audit the v0.1.0 code and run the 10-test offline baseline
- [x] Verify live provider request and response contracts against official documentation
- [x] Add a read-only live provider check and cover validation failures offline
- [x] Verify public Solana mainnet identity, native and token account reads, and keyless Jupiter routing
- [x] Verify CoinGecko Analyst access for SOL and USDC market data, USDC holder distribution, and SOL pools and trades
- [x] Verify the configured Gemini planner returns allowlisted tools for a test risk code
- [x] Verify a priced mainnet wallet scan with evidence and a paired Jupiter quote
- [x] Verify saved report retrieval on the running app
- [x] Verify dashboard rendering of a live saved report and progress, saved-report access, and timeout recovery during simulated slow scans
- [ ] Verify scheduled monitoring and optional Telegram delivery on the running app
- [ ] Parse recent transaction metadata, token deltas and instruction evidence
- [ ] Iterative incident investigation: test alternative causes and verify evidence IDs
- [ ] Store chronological observations and incidents; replay deterministic dated fixtures
- [ ] Add per-wallet configurable policy and rate limits, budget tracking and caching
- [ ] Harden public demo: fixture-only or constrained authenticated scans, HTTPS and privacy review
- [ ] API failure injection, E2E live acceptance, screenshot capture

## Phase 3 — submission
- [ ] Publish public GitHub repo after secret scan
- [ ] Deploy demo and confirm autonomous worker uptime
- [ ] Capture 2–4 real app screenshots or GIFs
- [ ] Record <=3-minute video: wallet scan, quote gap, agent investigation, evidence, monitoring
- [ ] Verify CoinGecko attribution and hackathon requirements; document API expiry

Each task is accepted after verification. Continue with scheduled monitoring acceptance, then build FR-10–13. See the [audit and roadmap](../AUDIT.md) for findings, configuration, and results.
