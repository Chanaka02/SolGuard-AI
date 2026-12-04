# SolGuard AI project instructions

- Read the README and the constitution, specification, architecture, and task checklist in `specs/` before changing behavior. Follow Spec-Driven Development. Explain significant architecture decisions before implementation and update acceptance criteria and contracts before major changes.
- Preserve working features and the single-service FastAPI, SQLite, and static dashboard architecture where practical. Track development progress and verification in `specs/04-tasks.md`.
- Keep Solana mainnet access read-only. Accept public wallet addresses only. Never request seed phrases or private keys, build signing flows, broadcast transactions, or move funds.
- Keep credentials server-side and out of source, test output, logs, and artifacts. Store local secrets in the ignored `.env` and keep `.env.example` free of real credentials.
- Verify current official API docs and use free-tier services where practical. Record which provider and account tier were actually tested.
- Keep demo fixtures isolated and visibly labeled. Never fabricate live data, transactions, or validation results. Use null for missing observations and attach provenance and retrieval time to risk evidence.
- Calculate prices, risk, and alert thresholds in code. AI may select allowlisted read-only tools. Validate evidence IDs and express uncertainty in investigations.
- Run the automated tests after editing and distinguish offline, live, and deployment validation. Before publishing, check for secrets and confirm the submission checklist, including attribution, two to four app captures, and a demo of up to three minutes.
