import asyncio, sqlite3, httpx, pytest
from app.core import MAINNET_GENESIS_HASH, risk, address_ok, num, SOL, USDC, Sources
from app import main
from fastapi.testclient import TestClient

def test_address():
    assert address_ok(SOL) and address_ok(USDC) and address_ok('1'*32)
    assert not address_ok('0'*32) and not address_ok('1'*33) and not address_ok('hello')

def test_risk_missing_not_low():
    r=risk({'mint':USDC});assert r['score']==0 and r['level']=='limited evidence' and r['missing']

def test_score_cap_and_evidence():
    a=dict(mint=USDC,liquidity=10000,value=1000,quote_value=500,mint_authority=True,freeze_authority=True,delegate=True,top10_percent=80,price=1)
    r=risk(a,{'liquidity':100000});assert r['score']==100 and len(r['flags'])==7 and all(f['evidence'] for f in r['flags'])

def test_threshold_boundary():
    a=dict(mint=USDC,liquidity=75000,value=1000,quote_value=900)
    codes={f['code'] for f in risk(a,{'liquidity':100000})['flags']};assert codes=={'LIQUIDITY_DROP','EXIT_GAP'}

def test_no_quote_not_zero():
    a=dict(mint=USDC,liquidity=100000,value=1000,quote_value=None)
    assert 'EXIT_GAP' not in {x['code'] for x in risk(a)['flags']}
    assert num('NaN') is None and num('-1') is None and num('0')==0

def test_market_mock(monkeypatch):
    monkeypatch.setenv('COINGECKO_API_KEY','test-only')
    def handle(r):
        assert r.headers['x-cg-pro-api-key']=='test-only';assert r.url.path.endswith('/tokens/'+USDC)
        return httpx.Response(200,json={'data':{'attributes':{'symbol':'USDC','price_usd':'0.99','total_reserve_in_usd':'200000'}}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            s=Sources(c);d=await s.market(USDC);assert d['price']==.99 and d['liquidity']==200000 and len(s.evidence)==1 and 'test-only' not in str(s.evidence)
    asyncio.run(run())

def test_quote_mock():
    def handle(r):
        assert r.method=='GET' and r.url.path=='/swap/v2/order' and 'taker' not in r.url.params
        return httpx.Response(200,json={'inputMint':SOL,'outputMint':USDC,'inAmount':'1000000000',
                                        'outAmount':'5000000','transaction':None})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as c:
            s=Sources(c);d=await s.quote(SOL,1000000000,.98);assert d['quote_value']==4.9
    asyncio.run(run())


def test_quote_evidence_distinguishes_cash_and_rejects_mismatched_route(monkeypatch):
    monkeypatch.setenv('JUPITER_API_KEY', 'mock-jupiter-key')

    def handle(request):
        assert request.headers['x-api-key'] == 'mock-jupiter-key'
        assert 'taker' not in request.url.params
        return httpx.Response(200, json={'inputMint': SOL, 'outputMint': USDC,
                                        'inAmount': '1', 'outAmount': '5000000'})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            sources = Sources(client)
            cash = await sources.quote(USDC, 1_000_000, .98)
            assert cash['quote_value'] == .98
            assert cash['valuation_basis'] == 'usdc_balance'
            assert cash['usdc_price_evidence'] == USDC + ':market'
            assert 'Jupiter' not in sources.evidence[0]['source']
            quote = await sources.safe('Jupiter quote', sources.quote(SOL, 100_000_000, .98))
            assert quote is None
            assert sources.errors == ['Jupiter quote: unavailable (Jupiter response did not match the quote request.)']
            assert len(sources.evidence) == 1

    asyncio.run(run())

def test_api(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DATA',tmp_path);monkeypatch.delenv('COINGECKO_API_KEY',raising=False);monkeypatch.delenv('APP_PASSWORD',raising=False)
    with TestClient(main.app) as c:
        assert c.get('/').status_code==200
        r=c.get('/api/demo').json();assert r['mode']=='demo';assert r['known_value']==sum(a['value'] for a in r['assets']);assert r['paired_quote_value']==sum(a['quote_value'] for a in r['assets'])
        ids={e['id'] for e in r['evidence']};assert all(set(f['evidence'])<=ids for a in r['assets'] for f in a['flags'])
        assert c.post('/api/scan',json={'wallet':'bad'}).status_code==422
        assert c.post('/api/scan',json={'wallet':SOL}).status_code==503
        assert c.get('/api/report/'+SOL).status_code==404
        assert c.get('/api/watch').json()=={'wallets':[]}

def test_auth(monkeypatch,tmp_path):
    monkeypatch.setattr(main,'DATA',tmp_path);monkeypatch.setenv('APP_PASSWORD','testing')
    with TestClient(main.app) as c:
        assert c.get('/api/health').status_code==401
        assert c.get('/api/health',auth=('solguard','testing')).status_code==200


def test_database_connection_closes_after_commit_and_rollback(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'DATA', tmp_path)
    with main.db() as connection:
        connection.execute('INSERT INTO watch VALUES (?)', (SOL,))
    with pytest.raises(sqlite3.ProgrammingError, match='closed database'):
        connection.execute('SELECT * FROM watch')
    with pytest.raises(RuntimeError):
        with main.db() as connection:
            connection.execute('INSERT INTO watch VALUES (?)', (USDC,))
            raise RuntimeError('rollback fixture')
    assert main.watched() == [SOL]
    (tmp_path / 'solguard.db').unlink()

@pytest.mark.parametrize('use_model', [False, True])
def test_full_live_pipeline_mock(monkeypatch, use_model):
    from datetime import datetime

    from app import core
    from app.forensics import SYSTEM_PROGRAM
    monkeypatch.setenv('COINGECKO_API_KEY','mock-key');monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    previous_time = '2026-12-05T10:00:00+00:00'
    current_time = '2026-12-05T11:00:00+00:00'
    block_time = int(datetime.fromisoformat('2026-12-05T10:30:00+00:00').timestamp())
    monkeypatch.setattr(core, 'now', lambda: current_time)
    if use_model:
        async def pick_pools_only(_self, _codes):
            return ['pools'], 'mock planner'
        monkeypatch.setattr(Sources, 'choose', pick_pools_only)
    real_client=httpx.AsyncClient
    def handle(r):
        if r.method=='POST':
            req=__import__('json').loads(r.content);method=req['method']
            if method=='getGenesisHash':result=MAINNET_GENESIS_HASH
            elif method=='getBalance':result={'value':1000000000}
            elif method=='getTokenAccountsByOwner':result={'value':[]}
            elif method=='getSignaturesForAddress':
                result = [{'signature': 'fixture-transfer', 'slot': 7, 'blockTime': block_time, 'err': None}]
            elif method=='getTransaction':
                result = {
                    'slot': 7, 'meta': {'err': None, 'fee': 5000, 'preBalances': [20000, 1],
                                       'postBalances': [14999, 2], 'innerInstructions': [],
                                       'preTokenBalances': [], 'postTokenBalances': []},
                    'transaction': {'signatures': ['fixture-transfer'], 'message': {
                        'accountKeys': [{'pubkey': SOL, 'signer': True}, {'pubkey': USDC, 'signer': False}],
                        'instructions': [{'programId': SYSTEM_PROGRAM, 'parsed': {'type': 'transfer',
                                          'info': {'source': SOL, 'destination': USDC, 'lamports': 1}}}],
                    }},
                }
            else:raise AssertionError(method)
            return httpx.Response(200,json={'result':result})
        path=r.url.path
        if path.endswith('/tokens/'+USDC):return httpx.Response(200,json={'data':{'attributes':{'symbol':'USDC','price_usd':'1','total_reserve_in_usd':'100000'}}})
        if path.endswith('/tokens/'+SOL):return httpx.Response(200,json={'data':{'attributes':{'symbol':'SOL','price_usd':'100','total_reserve_in_usd':'30000'}}})
        if path.endswith('/order'):return httpx.Response(200,json={'inputMint':SOL,'outputMint':USDC,
                                               'inAmount':'1000000000','outAmount':'75000000'})
        if path.endswith('/pools') or path.endswith('/trades'):return httpx.Response(200,json={'data':[]})
        raise AssertionError(path)
    monkeypatch.setattr(core.httpx,'AsyncClient',lambda **kw:real_client(transport=httpx.MockTransport(handle),**kw))
    r=asyncio.run(core.scan(SOL,{SOL:{'liquidity':100000,'observed_at':previous_time}}))
    assert r['mode']=='live' and r['known_value']==100 and r['paired_quote_value']==75 and r['quoted_count']==1
    assert r['assets'][0]['score'] == 100 and 'transactions' in r['tools']
    assert r['planner'] == ('mock planner' if use_model else 'rule-based planner')
    ids={e['id'] for e in r['evidence']};assert all(set(f['evidence'])<=ids for a in r['assets'] for f in a['flags'])
    [window] = r['incident_windows']
    assert (window['start'], window['end']) == (previous_time, current_time)
    assert set(window['evidence']) <= ids
    assert window['matches'][0]['signature'] == 'fixture-transfer'
    assert window['matches'][0]['evidence_id'] in ids


@pytest.mark.parametrize('market_status, old_report_preserved', [(401, True), (200, False)])
def test_scan_handles_market_outage_and_partial_coverage(monkeypatch, tmp_path, market_status,
                                                         old_report_preserved):
    import json

    from app import core

    monkeypatch.setattr(main, 'DATA', tmp_path)
    monkeypatch.setenv('COINGECKO_API_KEY', 'mock-key')
    monkeypatch.delenv('APP_PASSWORD', raising=False)
    real_client = httpx.AsyncClient

    def handle(request):
        if request.method == 'POST':
            method = json.loads(request.content)['method']
            results = {'getGenesisHash': MAINNET_GENESIS_HASH,
                       'getBalance': {'value': 1_000_000_000},
                       'getTokenAccountsByOwner': {'value': []}}
            return httpx.Response(200, json={'result': results[method]})
        if request.url.path.endswith('/tokens/' + USDC):
            return httpx.Response(market_status, json={'data': {'attributes': {'price_usd': None}}})
        assert request.url.path.endswith('/tokens/' + SOL)
        return httpx.Response(401 if old_report_preserved else 404, json={'error': 'test only'})

    monkeypatch.setattr(core.httpx, 'AsyncClient',
                        lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    with TestClient(main.app) as client:
        previous = {'wallet': SOL, 'observed_at': 'previous mock observation', 'assets': []}
        with main.db() as connection:
            connection.execute('INSERT INTO reports VALUES (?, ?)', (SOL, json.dumps(previous)))
        response = client.post('/api/scan', json={'wallet': SOL})
        saved = client.get('/api/report/' + SOL).json()
        if old_report_preserved:
            assert response.status_code == 502
            assert saved == previous
        else:
            assert response.status_code == 200
            assert saved == response.json()
            assert saved['known_value'] is None and saved['paired_quote_value'] is None
            assert saved['assets'][0]['price'] is None and saved['assets'][0]['quote_value'] is None
            assert any('HTTP 404' in warning for warning in saved['warnings'])


def test_live_check_does_not_send_secrets_or_mix_clusters(monkeypatch, capsys):
    import json

    from app import live_check

    monkeypatch.delenv('COINGECKO_API_KEY', raising=False)
    monkeypatch.setenv('SOLANA_RPC_URL', 'https://rpc.example/mock-secret')
    real_client = httpx.AsyncClient
    requests = []

    def handle(request):
        requests.append(request.url.host)
        if request.url.host == 'rpc.example':
            assert json.loads(request.content)['method'] == 'getGenesisHash'
            return httpx.Response(200, json={'result': 'different-cluster'})
        assert request.url.host == 'api.jup.ag'
        return httpx.Response(429, json={'error': 'mock-secret'})

    monkeypatch.setattr(live_check.httpx, 'AsyncClient',
                        lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw))
    assert asyncio.run(live_check.run(SOL)) == 1
    assert requests == ['rpc.example', 'api.jup.ag']
    output = capsys.readouterr().out
    assert output.startswith('RUN   Solana mainnet RPC\n')
    assert 'not connected to mainnet' in output and 'HTTP 429' in output
    assert 'SKIP  CoinGecko Analyst' in output and 'SKIP  Wallet scan' in output
    assert 'mock-secret' not in output and 'rpc.example' not in output
