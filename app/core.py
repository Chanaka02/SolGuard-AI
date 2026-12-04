"""Read-only evidence collection and deterministic risk policy."""
import os, asyncio, math, json, time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import httpx
from dotenv import load_dotenv
from .encoding import decode_base58
from .forensics import TOKEN_PROGRAMS, decode_transaction
from .incidents import liquidity_windows
load_dotenv(Path(__file__).resolve().parents[1] / '.env')
SOL='So11111111111111111111111111111111111111112'
USDC='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
MAINNET_GENESIS_HASH = '5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d'
SIGNATURE_LIMIT = 10
TRANSACTION_DETAIL_LIMIT = 3


class ProviderResponseError(RuntimeError):
    """A provider failure with a locally defined, credential-safe message."""


PROVIDER_ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError, RuntimeError,
                   IndexError, AttributeError, OverflowError)


def provider_error(error):
    if isinstance(error, httpx.HTTPStatusError):
        return f'HTTP {error.response.status_code}'
    if isinstance(error, ProviderResponseError):
        return str(error)
    return type(error).__name__


def now(): return datetime.now(timezone.utc).isoformat()
def address_ok(s):
    if not isinstance(s,str) or not 32<=len(s)<=44: return False
    try:
        return len(decode_base58(s)) == 32
    except ValueError:
        return False

def num(x):
    if isinstance(x, bool):
        return None
    try:
        v=float(x)
        return v if math.isfinite(v) and v>=0 else None
    except (ValueError,TypeError,OverflowError): return None

def risk(asset, previous=None):
    """Heuristic policy, not a probability of fraud or loss."""
    rules=[]
    def add(code,points,reason,ids): rules.append(dict(code=code,points=points,reason=reason,evidence=ids))
    mint=asset['mint']; ev=lambda kind:f'{mint}:{kind}'
    liq=asset.get('liquidity'); market=asset.get('value'); quote=asset.get('quote_value')
    if liq is not None and liq<50000: add('THIN_LIQUIDITY',30,'Reported token reserves across pools are below $50,000.',[ev('market')])
    old=(previous or {}).get('liquidity')
    if old is not None and old>0 and liq is not None and (old-liq)/old>=.25:
        add('LIQUIDITY_DROP',35,'Reported token reserves fell at least 25% since the previous live observation.',[ev('market'),ev('previous')])
    if market and quote is not None and (market-quote)/market>=.10:
        add('EXIT_GAP',35,'Indicative full-position swap value is at least 10% below reference value.',[ev('market'),ev('balance'),ev('quote')])
    if asset.get('mint_authority') is True: add('MINT_AUTHORITY',10,'Mint authority is active; this is not proof of fraud.',[ev('authority')])
    if asset.get('freeze_authority') is True: add('FREEZE_AUTHORITY',10,'Freeze authority is active; accounts may be frozen.',[ev('authority')])
    if asset.get('delegate') is True: add('DELEGATE',15,'At least one token account has a delegate with spending allowance.',[ev('balance')])
    if asset.get('top10_percent') is not None and asset['top10_percent']>=50: add('CONCENTRATION',20,'Reported top-10 holder share is at least 50%; pools or custodians may be included.',[ev('holders')])
    score=min(100,sum(r['points'] for r in rules))
    missing=[k for k in ('price','liquidity','quote_value','mint_authority','freeze_authority','top10_percent') if asset.get(k) is None]
    if mint==SOL: missing=[k for k in missing if k not in ('mint_authority','freeze_authority','top10_percent')]
    return dict(score=score,level='high' if score>=60 else 'elevated' if score>=30 else 'limited evidence' if missing else 'low',flags=rules,missing=missing)

class Sources:
    def __init__(self,client): self.c=client; self.evidence=[]; self.errors=[]; self.last_jup=0
    def record(self,id,source,url,data):
        self.evidence.append(dict(id=id,source=source,url=url,observed_at=now(),data=data))
    async def safe(self,name,call):
        try:return await call
        except PROVIDER_ERRORS as e:
            self.errors.append(f'{name}: unavailable ({provider_error(e)})');return None
    async def rpc(self,method,params):
        r=await self.c.post(os.getenv('SOLANA_RPC_URL','https://api.mainnet-beta.solana.com'),json={'jsonrpc':'2.0','id':1,'method':method,'params':params});r.raise_for_status(); data=r.json()
        if 'error' in data:
            raise ProviderResponseError(f'Solana RPC rejected {method}.')
        return data['result']
    async def require_mainnet(self):
        if await self.rpc('getGenesisHash', []) != MAINNET_GENESIS_HASH:
            raise ProviderResponseError('Solana RPC is not connected to mainnet.')
    async def cg(self,path):
        key=os.getenv('COINGECKO_API_KEY')
        if not key:raise RuntimeError('Missing CoinGecko key')
        r=await self.c.get('https://pro-api.coingecko.com/api/v3'+path,headers={'x-cg-pro-api-key':key});r.raise_for_status();return r.json()
    async def balances(self,wallet):
        cfg={'encoding':'jsonParsed','commitment':'confirmed'}
        native=await self.rpc('getBalance',[wallet,{'commitment':'confirmed'}]); balances={}
        if native['value']>0:balances[SOL]={'mint':SOL,'raw':int(native['value']),'decimals':9,'delegate':False}
        for program in TOKEN_PROGRAMS:
            result=await self.rpc('getTokenAccountsByOwner',[wallet,{'programId':program},cfg])
            for item in result['value']:
                i=item['account']['data']['parsed']['info']; a=i['tokenAmount']; raw=int(a['amount']); m=i['mint']
                if not address_ok(m) or raw < 0:
                    raise ProviderResponseError('Solana RPC returned an invalid token balance.')
                if not raw:continue
                b=balances.setdefault(m,{'mint':m,'raw':0,'decimals':int(a['decimals']),'delegate':False})
                b['raw']+=raw;b['delegate']|=bool(i.get('delegate') and int(i.get('delegatedAmount',{}).get('amount','0'))>0)
        for b in balances.values(): self.record(b['mint']+':balance','Solana RPC','https://explorer.solana.com/address/'+wallet,b.copy())
        return list(balances.values())
    async def market(self,mint):
        path=f'/onchain/networks/solana/tokens/{mint}';a=(await self.cg(path))['data']['attributes']
        d={'symbol':str(a.get('symbol') or mint[:8])[:30],'price':num(a['price_usd']) or None,'liquidity':num(a.get('total_reserve_in_usd'))}
        self.record(mint+':market','CoinGecko', 'https://www.geckoterminal.com/solana/tokens/'+mint,d.copy());return d
    async def authority(self,mint):
        if mint==SOL:return {'mint_authority':False,'freeze_authority':False}
        x=(await self.rpc('getAccountInfo',[mint,{'encoding':'jsonParsed','commitment':'confirmed'}]))['value']['data']['parsed']['info']
        d={'mint_authority':bool(x['mintAuthority']),'freeze_authority':bool(x['freezeAuthority'])};self.record(mint+':authority','Solana RPC','https://explorer.solana.com/address/'+mint,d.copy());return d
    async def holders(self,mint):
        a=(await self.cg(f'/onchain/networks/solana/tokens/{mint}/info'))['data']['attributes']; h=a.get('holders') or {}; dist=h.get('distribution_percentage') or {}; p=num(dist.get('top_10'))
        if p is not None and p>100:p=None
        d={'top10_percent':p};self.record(mint+':holders','CoinGecko','https://www.geckoterminal.com/solana/tokens/'+mint,d.copy());return d
    async def jupiter_order(self, mint, raw):
        await asyncio.sleep(max(0, 2.1 - (time.monotonic() - self.last_jup)))
        self.last_jup = time.monotonic()
        key = os.getenv('JUPITER_API_KEY')
        response = await self.c.get(
            'https://api.jup.ag/swap/v2/order',
            params={'inputMint': mint, 'outputMint': USDC, 'amount': str(raw)},
            headers={'x-api-key': key} if key else {},
        )
        response.raise_for_status()
        order = response.json()
        if order.get('error') or order.get('errorCode') or order.get('errorMessage'):
            raise ProviderResponseError('Jupiter did not return a usable route.')
        if (order.get('inputMint') != mint or order.get('outputMint') != USDC
                or order.get('inAmount') != str(raw) or order.get('transaction')):
            raise ProviderResponseError('Jupiter response did not match the quote request.')
        out = order.get('outAmount')
        if not isinstance(out, str) or not out.isascii() or not out.isdecimal() or int(out) <= 0:
            raise ProviderResponseError('Jupiter did not return a positive raw output amount.')
        return out

    async def quote(self, mint, raw, usdc_price):
        if usdc_price is None:
            return None
        if mint == USDC:
            out = str(raw)
            basis = 'usdc_balance'
            source = 'Solana RPC USDC balance + CoinGecko USDC price'
            url = f'https://www.geckoterminal.com/solana/tokens/{USDC}'
        else:
            out = await self.jupiter_order(mint, raw)
            basis = 'jupiter_quote'
            source = 'Jupiter indicative quote + CoinGecko USDC price'
            url = f'https://jup.ag/swap/{mint}-{USDC}'
        value = num(float(Decimal(out) / 10**6) * usdc_price)
        if value is None:
            raise ProviderResponseError('USDC valuation is outside the supported numeric range.')
        data = {
            'quote_value': value,
            'valuation_basis': basis,
            'output_usdc_raw': out,
            'input_raw': str(raw),
            'usdc_price': usdc_price,
            'usdc_price_evidence': f'{USDC}:market',
        }
        self.record(f'{mint}:quote', source, url, data.copy())
        return data
    async def transaction_details(self, wallet, signature, slot):
        result = await self.rpc('getTransaction', [signature, {
            'commitment': 'confirmed', 'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 0,
        }])
        if result is None or result.get('meta') is None:
            return None
        signatures = result['transaction']['signatures']
        if not signatures or signatures[0] != signature or result['slot'] != slot:
            raise ProviderResponseError('Solana transaction did not match the requested signature and slot.')
        return decode_transaction(result, wallet)

    async def transactions(self, wallet):
        signatures = await self.rpc('getSignaturesForAddress', [wallet, {
            'limit': SIGNATURE_LIMIT, 'commitment': 'confirmed',
        }])
        timeline = []
        for signature in signatures[:SIGNATURE_LIMIT]:
            entry = {'signature': signature['signature'], 'block_time': signature.get('blockTime'),
                     'failed': signature['err'] is not None, 'slot': signature['slot']}
            evidence_id = f"tx:{entry['signature']}"
            self.record(evidence_id, 'Solana RPC', f"https://explorer.solana.com/tx/{entry['signature']}", entry.copy())
            entry.update(details=None, details_status='not_requested', details_evidence_id=None)
            timeline.append(entry)

        selected = timeline[:TRANSACTION_DETAIL_LIMIT]
        observations = await asyncio.gather(*(
            self.safe(f"Transaction {entry['signature'][:12]}",
                      self.transaction_details(wallet, entry['signature'], entry['slot']))
            for entry in selected
        ))
        for entry, details in zip(selected, observations):
            if details is None:
                entry['details_status'] = 'unavailable'
                continue
            signature = entry['signature']
            evidence_id = f'tx:{signature}:details'
            self.record(evidence_id, 'Solana RPC getTransaction', f'https://explorer.solana.com/tx/{signature}', {
                'wallet': wallet, 'signature': signature, 'slot': entry['slot'], 'failed': entry['failed'], **details,
            })
            entry.update(details=details, details_status='available', details_evidence_id=evidence_id)
        return timeline
    async def pools(self,mint):
        a=(await self.cg(f'/onchain/networks/solana/tokens/{mint}/pools'))['data']; d=[{'address':p['attributes']['address'],'name':p['attributes'].get('name'),'reserve_usd':num(p['attributes'].get('reserve_in_usd'))} for p in a[:5]]
        self.record(mint+':pools','CoinGecko','https://www.geckoterminal.com/solana/tokens/'+mint,d);return d
    async def trades(self,mint):
        a=(await self.cg(f'/onchain/networks/solana/tokens/{mint}/trades'))['data'];d=[{k:x['attributes'].get(k) for k in ('tx_hash','kind','volume_in_usd','block_timestamp')} for x in a[:10]]
        self.record(mint+':trades','CoinGecko','https://www.geckoterminal.com/solana/tokens/'+mint,d);return d
    async def choose(self,flags):
        key=os.getenv('GEMINI_API_KEY'); model=os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite'); allowed={'pools','trades','transactions'}
        fallback=['pools','trades','transactions'] if flags else []
        if not key or not flags:return fallback,'rule-based planner'
        async def ask():
            r=await self.c.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',headers={'x-goog-api-key':key},json={'contents':[{'parts':[{'text':'Choose up to 3 read-only investigation tools from pools, trades, transactions for these deterministic risk codes. Return JSON {"tools":[...]}. No other output. Codes: '+json.dumps(flags)}]}],'generationConfig':{'responseMimeType':'application/json'}});r.raise_for_status();out=json.loads(r.json()['candidates'][0]['content']['parts'][0]['text']);return list(dict.fromkeys(t for t in out['tools'] if isinstance(t,str) and t in allowed))[:3]
        choice=await self.safe('Gemini planner',ask());return (choice,'Gemini tool planner') if choice else (fallback,'rule-based planner (AI unavailable or empty)')

async def scan(wallet,previous=None):
    if not address_ok(wallet):raise ValueError('Invalid Solana public address')
    if not os.getenv('COINGECKO_API_KEY'):
        raise ProviderResponseError('Configure COINGECKO_API_KEY in .env first.')
    previous=previous or {}; assets=[]
    async with httpx.AsyncClient(timeout=15,follow_redirects=False) as c:
        s = Sources(c)
        await s.require_mainnet()
        balances = await s.balances(wallet)
        stable=await s.safe('USDC market',s.market(USDC));up=(stable or {}).get('price')
        if stable is not None and up is None:
            s.errors.append('CoinGecko USDC price unavailable; exit estimates could not be valued.')
        market_available = stable is not None
        # Native SOL first; remaining assets ordered by mint for reproducibility, not value.
        balances.sort(key=lambda b:(b['mint']!=SOL,b['mint']));limit=max(1,min(20,int(os.getenv('MAX_ASSETS','8'))))
        for b in balances[:limit]:
            mint=b['mint']; a=dict(b); a['quantity']=str(Decimal(b['raw'])/Decimal(10)**b['decimals']);a['symbol']=mint[:8]
            m=stable if mint==USDC else await s.safe('CoinGecko market '+mint[:8],s.market(mint))
            market_available |= m is not None
            a.update(dict.fromkeys(('price', 'liquidity', 'quote_value', 'valuation_basis',
                                    'mint_authority', 'freeze_authority', 'top10_percent')))
            a.update(m or {});a.update(await s.safe('Mint authority '+mint[:8],s.authority(mint)) or {})
            if mint!=SOL:a.update(await s.safe('CoinGecko holders',s.holders(mint)) or {})
            q=await s.safe('Exit estimate '+mint[:8],s.quote(mint,b['raw'],up));a.update(q or {})
            a['value']=num(float(a['quantity'])*a['price']) if a['price'] is not None else None
            old=previous.get(mint)
            if old:s.record(mint+':previous','Stored previous live scan','https://www.geckoterminal.com/solana/tokens/'+mint,old)
            a.update(risk(a,old));assets.append(a)
        if not market_available:
            raise ProviderResponseError('CoinGecko market requests failed. Run the live check for details.')
        flagged=sorted([a for a in assets if a['flags']],key=lambda a:a['score'],reverse=True)
        codes=sorted({f['code'] for a in flagged for f in a['flags']});tools,planner=await s.choose(codes);findings=[];timeline=[]
        if 'LIQUIDITY_DROP' in codes and 'transactions' not in tools:
            tools = [*tools, 'transactions']
        if flagged:
            target=flagged[0]['mint']
            if 'pools' in tools:
                p=await s.safe('Investigation pools',s.pools(target));findings.append({'text':f'{len(p)} pools inspected; pool reserves are not proof of migration.' if p is not None else 'Pool evidence unavailable.','evidence':[target+':pools'] if p is not None else []})
            if 'trades' in tools:
                t=await s.safe('Investigation trades',s.trades(target));findings.append({'text':f'{len(t)} recent trades retrieved; activity alone does not establish cause or identity.' if t is not None else 'Trade evidence unavailable.','evidence':[target+':trades'] if t is not None else []})
        if 'transactions' in tools:timeline=await s.safe('Wallet timeline',s.transactions(wallet)) or []
        values = [a['value'] for a in assets if a['value'] is not None]
        paired = [a for a in assets if a['value'] is not None and a['quote_value'] is not None]
        known = num(sum(values)) if values or not balances else None
        return {'mode':'live','wallet':wallet,'observed_at':now(),'assets':assets,'asset_count':len(balances),'scanned_count':len(assets),'known_value':known,'priced_count':len(values),'paired_market_value':num(sum(a['value'] for a in paired)) if paired else None,'paired_quote_value':num(sum(a['quote_value'] for a in paired)) if paired else None,'quoted_count':len(paired),'planner':planner,'tools':tools,'findings':findings,'timeline':timeline,'incident_windows':liquidity_windows(assets,timeline,s.evidence,SOL),'evidence':s.evidence,'warnings':s.errors+(['Asset cap reached; totals are partial.'] if len(balances)>limit else [])}
