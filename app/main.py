import asyncio, os, json, sqlite3, secrets, base64
from pathlib import Path
from contextlib import asynccontextmanager, closing, contextmanager
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .core import PROVIDER_ERRORS, address_ok, provider_error, risk, scan
DATA=Path(os.getenv('DATA_DIR','./data')); STATIC=Path(__file__).parent/'static'; lock=asyncio.Lock()

@contextmanager
def db():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / 'solguard.db')) as connection, connection:
        connection.execute('CREATE TABLE IF NOT EXISTS reports(wallet TEXT PRIMARY KEY, body TEXT NOT NULL)')
        connection.execute('CREATE TABLE IF NOT EXISTS watch(wallet TEXT PRIMARY KEY)')
        yield connection

def latest(wallet):
    with db() as c:r=c.execute('SELECT body FROM reports WHERE wallet=?',(wallet,)).fetchone()
    return json.loads(r[0]) if r else None

def watched():
    with db() as c:return [r[0] for r in c.execute('SELECT wallet FROM watch')]

async def notify(report,old):
    token=os.getenv('TELEGRAM_BOT_TOKEN'); chat=os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat:return
    before={(a['mint'],f['code']) for a in (old or {}).get('assets',[]) for f in a['flags']}
    new=[(a,f) for a in report['assets'] for f in a['flags'] if (a['mint'],f['code']) not in before]
    if not new:return
    msg='SolGuard AI | Live risk alert\n'+report['wallet']+'\n'+ '\n'.join(f"{a['mint'][:12]}…: {f['reason']}" for a,f in new[:8])+'\nData: CoinGecko, Solana RPC, Jupiter. Check dashboard evidence.'
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r=await c.post(f'https://api.telegram.org/bot{token}/sendMessage',json={'chat_id':chat,'text':msg});r.raise_for_status()
    except httpx.HTTPError:report['warnings'].append('Telegram delivery failed.')

async def run_scan(wallet):
    async with lock:
        old = latest(wallet)
        previous = {}
        if old:
            timestamps = {entry['id']: entry.get('observed_at') for entry in old.get('evidence', [])}
            for asset in old['assets']:
                mint = asset['mint']
                previous[mint] = {
                    'liquidity': asset.get('liquidity'),
                    'observed_at': timestamps.get(f'{mint}:market') or old['observed_at'],
                }
        report=await scan(wallet,previous);await notify(report,old)
        with db() as c:c.execute('INSERT OR REPLACE INTO reports VALUES (?,?)',(wallet,json.dumps(report,allow_nan=False)))
        return report

async def monitor():
    interval=max(300,int(os.getenv('MONITOR_INTERVAL_SECONDS','900')))
    while True:
        for wallet in watched():
            try:await run_scan(wallet)
            except Exception:print('Scheduled scan failed; previous observation retained.',flush=True)
        await asyncio.sleep(interval)

@asynccontextmanager
async def lifespan(app):
    with db():pass
    task=asyncio.create_task(monitor());yield;task.cancel()
    try:await task
    except asyncio.CancelledError:pass

app=FastAPI(title='SolGuard AI',version='0.1.0',lifespan=lifespan)
@app.middleware('http')
async def guard(request:Request,call_next):
    pw=os.getenv('APP_PASSWORD','')
    if pw:
        auth=request.headers.get('authorization','');expected='Basic '+base64.b64encode(('solguard:'+pw).encode()).decode()
        if not secrets.compare_digest(auth.encode(),expected.encode()):return JSONResponse({'detail':'Authentication required'},401,headers={'WWW-Authenticate':'Basic realm="SolGuard"'})
    elif request.client and request.client.host not in ('127.0.0.1','::1','testclient'):
        return JSONResponse({'detail':'Set APP_PASSWORD before remote access'},403)
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin=request.headers.get('origin');host=request.headers.get('host');
        if origin and origin not in ('http://'+str(host),'https://'+str(host)):return JSONResponse({'detail':'Cross-origin writes blocked'},403)
    response=await call_next(request);response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff';return response

class Wallet(BaseModel):wallet:str

def checked(wallet):
    if not address_ok(wallet):raise HTTPException(422,'Enter a valid Solana public address.')
    return wallet

@app.get('/')
async def home():return FileResponse(STATIC/'index.html')
app.mount('/static',StaticFiles(directory=STATIC),name='static')
@app.get('/api/health')
async def health():return {'status':'ok','coingecko_configured':bool(os.getenv('COINGECKO_API_KEY')),'jupiter_configured':bool(os.getenv('JUPITER_API_KEY')),'ai_configured':bool(os.getenv('GEMINI_API_KEY')),'telegram_configured':bool(os.getenv('TELEGRAM_BOT_TOKEN') and os.getenv('TELEGRAM_CHAT_ID'))}
@app.post('/api/scan')
async def scan_route(body:Wallet):
    wallet=checked(body.wallet)
    if not os.getenv('COINGECKO_API_KEY'):raise HTTPException(503,'Configure COINGECKO_API_KEY in .env first.')
    if lock.locked():raise HTTPException(429,'Another scan is running. Try again after it finishes.')
    try:return await run_scan(wallet)
    except PROVIDER_ERRORS as error:
        raise HTTPException(502, f'Live scan failed ({provider_error(error)}). See the README live check.') from None
@app.get('/api/report/{wallet}')
async def report(wallet:str):
    r=latest(checked(wallet))
    if not r:raise HTTPException(404,'No completed live scan.')
    return r
@app.get('/api/watch')
async def watch_list():return {'wallets':watched()}
@app.post('/api/watch')
async def watch(body:Wallet):
    wallet=checked(body.wallet)
    if not os.getenv('COINGECKO_API_KEY'):raise HTTPException(503,'Configure CoinGecko first.')
    with db() as c:
        if len(watched())>=3 and wallet not in watched():raise HTTPException(409,'Watch limit is three wallets.')
        c.execute('INSERT OR IGNORE INTO watch VALUES (?)',(wallet,))
    return {'wallets':watched()}
@app.delete('/api/watch/{wallet}')
async def unwatch(wallet:str):
    with db() as c:c.execute('DELETE FROM watch WHERE wallet=?',(checked(wallet),))
    return {'wallets':watched()}
@app.get('/api/demo')
async def demo():
    assets=[];evidence=[]
    for i,(symbol,value,quote,liq,old) in enumerate([('DEMO-SOL',4000,3980,10000000,10000000),('DEMO-A',3000,900,18000,100000),('DEMO-B',2000,1300,75000,75000),('DEMO-USDC',1000,1000,1000000,1000000)]):
        mint=f'fixture-{i}';a=dict(mint=mint,symbol=symbol,quantity=str(value),price=1,value=value,quote_value=quote,liquidity=liq,mint_authority=i==1,freeze_authority=False,delegate=False,top10_percent=65 if i==1 else 20)
        for kind,data in [('market',{'price':1,'liquidity':liq}),('quote',{'quote_value':quote}),('balance',{'quantity':str(value)}),('authority',{'mint_authority':i==1,'freeze_authority':False}),('holders',{'top10_percent':a['top10_percent']}),('previous',{'liquidity':old})]:evidence.append(dict(id=mint+':'+kind,source='Synthetic fixture',url=None,observed_at=None,data=data))
        a.update(risk(a,{'liquidity':old}));assets.append(a)
    return dict(mode='demo',wallet='Synthetic demonstration — no blockchain address',observed_at=None,assets=assets,asset_count=4,scanned_count=4,priced_count=4,quoted_count=4,known_value=10000,paired_market_value=10000,paired_quote_value=7180,planner='Rule-based demonstration',tools=[],findings=[{'text':'Synthetic example: liquidity falls and the indicative exit discount increases. No real incident is alleged.','evidence':['fixture-1:previous','fixture-1:market','fixture-1:quote']}],timeline=[],evidence=evidence,warnings=['Synthetic fixtures only. No live API calls, wallet or AI inference.'])
