# Technical architecture

```mermaid
flowchart TD
  UI[Dashboard] --> API[FastAPI]
  Worker[Periodic monitor] --> API
  API --> Collect[Evidence collectors]
  Collect --> CG[CoinGecko Analyst REST]
  Collect --> RPC[Solana RPC]
  Collect --> JUP[Jupiter read-only order]
  Collect --> Policy[Deterministic policy]
  Policy --> Planner[Gemini or rules planner]
  Planner --> Tools[Allowlisted pool/trade/signature tools]
  Tools --> Ledger[Evidence report]
  Ledger --> DB[(SQLite latest report/watchlist)]
  Ledger --> UI
  Ledger --> Telegram[Optional Telegram alert]
```

## Decisions
Single process, async HTTP, static browser UI, SQLite persistent volume. This replaces React/PostgreSQL/LangGraph to minimize dependencies and free hosting overhead. Gemini selects investigative tools using risk codes only, not raw wallet addresses or untrusted provider text. The agent does not yet perform iterative LLM reasoning. Use local first; optional Oracle Always Free VM if capacity and account eligibility permit; Render free sleep makes it inappropriate for an always-on agent. Docker supports migration to VM. Use one Uvicorn worker and HTTPS reverse proxy for remote use. Never expose unauthenticated live scanning to public internet.

`python -m app.live_check` calls the production adapters directly and prints a provider checklist. The optional wallet check calls the scan collector without entering the persistence or alert path. Jupiter routing is checked independently of CoinGecko so missing pricing credentials cannot hide a Jupiter failure. The scanner verifies mainnet identity before collecting holdings and returns partial reports when at least one CoinGecko market request returns a token record. The API and CLI expose only provider labels and sanitized failure categories. Environment variables take precedence over the local project-root `.env` file.

The dashboard reads the selected wallet's latest report while its live scan request is pending. A saved report stays visible with its original observation time until the fresh report arrives. The browser limits how long it waits for requests and shows any live scan failure beside the saved data.

The investigation transaction tool keeps its existing signature lookup and makes up to three parallel `getTransaction` reads with `jsonParsed`, confirmed commitment, and transaction version 0 support. A deterministic parser extracts wallet roles, balance changes, and supported parsed actions. It stores derived evidence beside the existing report and keeps provider failures local to the affected detail entry.

The parser also classifies supported direct transfers and Jupiter v6 routes from validated instruction and balance evidence. A liquidity-drop flag ensures the bounded transaction tool runs regardless of planner selection. The report joins successful decoded wallet activity to the affected asset and the interval between the two market observations.

Each SQLite operation closes its connection after committing or rolling back. This releases file handles when the monitoring service stops, including on Windows.

## API contracts
- GET /api/health: configuration booleans, including whether a Jupiter key is configured. It does not call providers.
- GET /api/demo: standalone fixture report.
- POST /api/scan {wallet}: fresh live scan and persisted report; 422 invalid, 503 missing key, 429 busy, 502 upstream failure.
- GET /api/report/{wallet}: latest saved live report or 404.
- GET/POST /api/watch, DELETE /api/watch/{wallet}: persistent monitoring configuration.
- Report: mode, wallet, observed_at, assets, asset_count, scanned_count, priced_count, quoted_count, known_value, paired_market_value, paired_quote_value, planner, tools, findings, timeline, evidence, warnings.
- Recent timeline rows include `details_status` and nullable `details` and `details_evidence_id`. Older reports can omit these fields. Detail evidence includes wallet roles, raw balance changes, and wallet-related parsed instructions from Solana RPC.
- Live reports can include `incident_windows`. Each entry contains the asset, bounds, timeline coverage, matching transaction signatures, and evidence IDs. Transaction details include a `classification` with its instruction evidence when supported.

## References
- CoinGecko: https://docs.coingecko.com/reference/token-data-contract-address ; https://docs.coingecko.com/reference/token-info-contract-address ; https://docs.coingecko.com/reference/endpoint-overview
- Solana RPC: https://solana.com/developers/docs/rpc/http
- Jupiter quote-only: https://developers.jup.ag/docs/swap/order-and-execute
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing
- Hosting: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm ; https://render.com/docs/free
