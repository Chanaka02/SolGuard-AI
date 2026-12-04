# SolGuard AI
Read-only Solana wallet risk agent. Initial implementation v0.1.0 for the CoinGecko Long Tail hackathon AI Agents track. **Not a complete submission yet.** See `specs/` for constitution, requirements, architecture and tracked tasks.

## Quick start (Windows PowerShell)
Requires Python 3.11+.
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000 and click **Load synthetic demo**. To scan live, stop server (Ctrl+C), edit `.env` locally with your CoinGecko Analyst key and restart. Enter a public Solana wallet address. No keys are needed for the demo. API docs: http://127.0.0.1:8000/docs.

Linux/macOS: `python3 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`, `cp .env.example .env`, `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.

## Configuration
- `COINGECKO_API_KEY`: hackathon Analyst key, required for live mode. Do not commit or paste in chat. Access ends Dec 31 2026 according to hackathon terms.
- `SOLANA_RPC_URL`: default public mainnet endpoint; use your own free Helius RPC if public throttles. https://dashboard.helius.dev/
- `JUPITER_API_KEY` is optional. Keyless quotes worked in the live check. A free key provides a higher rate limit. [Jupiter API setup](https://developers.jup.ag/docs/portal/setup)
- `GEMINI_API_KEY`: optional, https://aistudio.google.com/apikey. Set `GEMINI_MODEL` to a free text model available on your account. Default candidate is `gemini-3.5-flash-lite`; verify availability and quota. No billing required by this app; do not enable a paid plan unless you choose to. If absent/error, rule-based planner is explicitly reported.
- Telegram: optional BotFather bot token and your chat ID. Start the bot yourself first. New risk flags produce alerts; no guarantee of delivery.
- `APP_PASSWORD`: use a long random password when using Docker or remote service; HTTP Basic username `solguard`. Remote service requires HTTPS. Do not expose open access to expensive live endpoints.

## How CoinGecko API is used
The Analyst REST API supplies token prices and aggregate token reserves (`price_usd` and `total_reserve_in_usd`), top-10 holder distribution, token pools, and recent trades. Aggregate token reserves measure the USD value of the requested token across its pools. The CoinGecko USDC price converts held USDC and Jupiter quote output to USD. Every stored market observation includes a source link and retrieval time. [CoinGecko onchain API](https://docs.coingecko.com/docs/querying-onchain-data)

Market and onchain data powered by [CoinGecko API](https://www.coingecko.com/en/api/).

## How Solana is used
RPC reads native SOL, SPL and Token-2022 accounts, mint/freeze authorities and recent transaction signatures. Jupiter supplies per-position indicative quotes. No private keys, signing, smart contract or transaction submission. Wallet holdings coverage is limited (no full DeFi position discovery, NFT appraisal, staking balances or simultaneous liquidation). Quotes may differ from executable prices; USDC converted using observed price, not assumed $1.

## Autonomous monitoring
Click Monitor wallet, then leave the server running. The worker checks up to three watched wallets on its interval. Use Latest saved report to retrieve observations and Stop monitoring to remove a wallet. The first scan establishes a liquidity baseline. Alert deduplication compares previous report flags, and an unsuccessful scan preserves the previous report. SQLite persists the latest report and watchlist.

## Transaction evidence

Gemini or the rule-based planner can select the transaction investigation tool when there are flagged assets. **Recent wallet transactions** lists up to 10 signatures. Open **Wallet activity** on the newest entries to inspect up to three decoded transactions. Supported direct transfers and Jupiter v6 swaps receive a classification when the wallet balance changes agree with the instructions. Insufficient or ambiguous evidence yields **Unknown**. [Solana getTransaction](https://solana.com/developers/docs/rpc/http/gettransaction) · [Jupiter instruction parser](https://github.com/jup-ag/instruction-parser)

A liquidity-drop alert also triggers the transaction check. Its observation window shows wallet activity involving the affected asset between consecutive market observations, alongside links to both reserve readings and the matching transactions. The report gives the number of decoded transactions in the window so you can assess coverage.

## Docker / deployment
Set `APP_PASSWORD` in .env, then `docker compose up --build -d`. Visit localhost:8000, username solguard. Compose binds only loopback; use SSH tunnel or authenticated HTTPS reverse proxy if on a VM. One worker only. SQLite data in named volume. Oracle Always Free is a candidate, capacity and eligibility not guaranteed. Render free is suitable only for a manual demo; it sleeps and cannot reliably run the monitor. No infrastructure has been provisioned. Keep demo private or expose a fixture-only instance after hardening.

## Tests
`python -m pytest -q` runs offline policy and API tests, including mocked upstream calls. `node --check app/static/app.js` checks JavaScript syntax. See the [development checklist](specs/04-tasks.md) for the latest verification results.

## Live integration check (Windows PowerShell)

1. From the project root, copy `.env.example` to `.env` if it does not exist. Open `.env` in your editor and fill in `COINGECKO_API_KEY` with your Analyst key. Use the default Solana RPC and leave the Jupiter key blank for the first run.
2. Run the provider checks from the project root. Progress and results appear in the terminal. Each provider has a `RUN` line while the request is in progress.

   ```powershell
   .\.venv\Scripts\python.exe -m app.live_check
   ```

3. Run the same checks with a public mainnet wallet that holds a routable asset such as SOL. When PowerShell shows **Public Solana mainnet wallet address**, paste the address and press Enter. The command prints coverage and verifies evidence references.

   ```powershell
   $solguardWallet = Read-Host 'Public Solana mainnet wallet address'
   .\.venv\Scripts\python.exe -m app.live_check --wallet $solguardWallet
   ```

4. Start or restart Uvicorn with the quick-start command above. At `http://127.0.0.1:8000`, scan the same wallet, check the price and quote coverage and open evidence entries. Click **Latest saved report** to verify persistence. Enable monitoring and confirm that the observation time advances on a later scan.

CoinGecko HTTP `401` or `403` calls for checking the Analyst key and plan access. A throttled RPC can be replaced with a dedicated mainnet URL. For repeated Jupiter throttling, add a free `JUPITER_API_KEY` in `.env`. Run the checks again after changing configuration. On Linux or macOS use `python -m app.live_check` in the activated virtual environment. [CoinGecko authentication](https://docs.coingecko.com/reference/authentication) · [Solana RPC limits](https://solana.com/developers/docs/references/clusters) · [Jupiter API setup](https://developers.jup.ag/docs/portal/setup)

## Demo story and submission status
Open synthetic demo (explicitly labeled); inspect paired valuation gap and evidence. Then scan an actual wallet with credentials, open the evidence, demonstrate monitoring and optional Telegram. Capture screenshots only from the running app; record <=3 min demo. The source is not yet published, hosted or recorded. No actual screenshots included in this initial version. Follow `specs/04-tasks.md` for remaining work.

## Limitations
Heuristic scores are not scam probabilities or investment advice. Missing data is not evidence of safety. This prototype retains only the latest scan, supports limited assets, and has no comprehensive transaction decoding, public multi-user auth, or advanced rate-limit handling. Individual quotes are not a portfolio liquidation guarantee. Provider calls and AI model availability must be checked using the actual account before submission.
