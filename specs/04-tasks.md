# Development tasks

## Phase 1 — initial implementation
- [x] Constitution, feature requirements, architecture and API contracts
- [x] Wallet/RPC, CoinGecko, Jupiter adapters
- [x] Risk calculations and evidence references
- [x] Optional Gemini tool planner with deterministic fallback
- [x] Dashboard and isolated synthetic demo
- [x] SQLite persistence, scheduled watchlist, optional Telegram
- [x] Local setup, Docker files, offline test suite
- [ ] Live provider verification with local user-owned credentials

## Phase 2 — live integration and competitive differentiators
- [x] Audit the v0.1.0 code and run the 10-test offline baseline
- [x] Verify live provider request and response contracts against official documentation
- [x] Add a read-only live provider check and cover validation failures offline
- [x] Verify public Solana mainnet identity, native and token account reads, and keyless Jupiter routing
- [ ] Verify CoinGecko Analyst access and a priced mainnet wallet scan with evidence and a paired Jupiter quote
- [ ] Verify saved report, monitoring, and optional integrations on the running app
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

Each task is accepted after verification. Continue with the FR-01 through FR-09 live smoke test, then build FR-10–13. See the [audit and roadmap](../AUDIT.md) for findings, configuration, and results.
