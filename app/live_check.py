"""Check live provider contracts without saving reports or delivering alerts."""

import argparse
import asyncio
import os

import httpx

from .core import PROVIDER_ERRORS, SOL, USDC, Sources, address_ok, provider_error, scan


async def check(label, request, usable=lambda _: True):
    print(f'RUN   {label}', flush=True)
    try:
        result = await request
    except PROVIDER_ERRORS as error:
        print(f'FAIL  {label} ({provider_error(error)})')
        return False
    if not usable(result):
        print(f'FAIL  {label} (no usable data returned)')
        return False
    print(f'PASS  {label}')
    return True


def usable_market(data):
    return data['price'] is not None and data['liquidity'] is not None


def wallet_coverage(report):
    assets = report['assets']
    quotes = [asset for asset in assets
              if asset['valuation_basis'] == 'jupiter_quote' and asset['value'] is not None]
    print(f"      {report['scanned_count']}/{report['asset_count']} assets scanned, "
          f"{report['priced_count']} priced, {len(quotes)} paired Jupiter quotes")
    print(f"      Planner: {report['planner']}")
    for warning in report['warnings']:
        print(f'      {warning}')
    evidence_ids = {item['id'] for item in report['evidence']}
    references = [ref for asset in assets for flag in asset['flags'] for ref in flag['evidence']]
    references += [ref for finding in report['findings'] for ref in finding['evidence']]
    for window in report.get('incident_windows', []):
        references.extend(window['evidence'])
        references.extend(match['evidence_id'] for match in window['matches'])
    for asset in quotes:
        references.extend((f"{asset['mint']}:quote", asset['usdc_price_evidence']))
    return bool(report['mode'] == 'live' and quotes and set(references) <= evidence_ids)


async def run(wallet=None):
    results = []
    coin_gecko_configured = bool(os.getenv('COINGECKO_API_KEY'))
    jupiter_mode = 'key configured' if os.getenv('JUPITER_API_KEY') else 'keyless'
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        source = Sources(client)
        mainnet = await check('Solana mainnet RPC', source.require_mainnet())
        results.append(mainnet)
        if mainnet:
            results.append(await check('Solana account reads', source.balances(SOL)))
        results.append(await check(f'Jupiter SOL to USDC quote ({jupiter_mode})',
                                   source.jupiter_order(SOL, 100_000_000)))
        if not coin_gecko_configured:
            print('SKIP  CoinGecko Analyst (set COINGECKO_API_KEY in .env)')
            results.append(False)
        else:
            sol_market = await check('CoinGecko SOL market', source.market(SOL), usable_market)
            results.append(sol_market)
            if sol_market:
                results.append(await check('CoinGecko USDC market', source.market(USDC), usable_market))
                results.append(await check('CoinGecko USDC holder distribution', source.holders(USDC),
                                           lambda data: data['top10_percent'] is not None))
                results.append(await check('CoinGecko SOL pools', source.pools(SOL), bool))
                results.append(await check('CoinGecko SOL trades', source.trades(SOL), bool))

    if wallet and mainnet and coin_gecko_configured:
        results.append(await check('Wallet scan and evidence', scan(wallet), wallet_coverage))
    elif wallet:
        print('SKIP  Wallet scan (requires mainnet RPC and the CoinGecko key)')
    else:
        print('SKIP  Wallet scan (pass a public mainnet address with --wallet)')
    return 0 if all(results) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wallet', help='public mainnet wallet with a routable asset such as SOL')
    args = parser.parse_args()
    if args.wallet is not None and not address_ok(args.wallet):
        parser.error('--wallet must be a valid Solana public address')
    return asyncio.run(run(args.wallet))


if __name__ == '__main__':
    raise SystemExit(main())
