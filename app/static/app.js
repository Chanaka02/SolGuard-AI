const $=id=>document.getElementById(id), money=n=>n==null?'Unavailable':new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n);
function node(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e}
function clear(id){$(id).replaceChildren();return $(id)}
const REQUEST_TIMEOUT_MS = 10_000;
const SCAN_TIMEOUT_MS = 150_000;
let activeScan = null;

async function api(path, method = 'GET', body, timeout = REQUEST_TIMEOUT_MS) {
    const signal = AbortSignal.timeout(timeout);
    const response = await fetch('/api/' + path, {
        method,
        headers: {'Content-Type': 'application/json'},
        body: body ? JSON.stringify(body) : undefined,
        signal,
    }).catch(error => {
        if (error instanceof TypeError) throw new Error('Could not reach the dashboard server.');
        throw error;
    });
    const data = await response.json().catch(error => {
        if (signal.aborted) throw signal.reason;
        if (!(error instanceof SyntaxError)) throw error;
        return null;
    });
    if (!response.ok) {
        const detail = typeof data?.detail === 'string' ? data.detail : `Request failed (HTTP ${response.status}).`;
        throw Object.assign(new Error(detail), {status: response.status});
    }
    if (!data) throw new Error('The dashboard received an unreadable response.');
    return data;
}
function render(r){$('report').hidden=false;$('mode').textContent=r.mode==='demo'?'SYNTHETIC DEMO':'LIVE OBSERVATION';$('stamp').textContent=r.observed_at?new Date(r.observed_at).toLocaleString():'Not live data';const m=clear('metrics');for(const [label,v] of [['Known market value',r.priced_count||r.asset_count===0?money(r.known_value):'Unavailable'],['Comparable exit estimate',r.quoted_count?money(r.paired_quote_value):'Unavailable'],['Paired valuation gap',r.paired_market_value!=null&&r.paired_quote_value!=null?money(r.paired_market_value-r.paired_quote_value):'Unavailable']]){const x=node('div',null,'metric');x.append(node('span',label,'muted'),node('strong',v));m.append(x)}$('coverage').textContent=`${r.scanned_count}/${r.asset_count} assets scanned · ${r.priced_count} priced · ${r.quoted_count} paired exit estimates · ${r.wallet}`;const a=clear('assets');for(const x of r.assets){const tr=node('tr');let td=node('td',x.symbol);td.append(node('small',x.mint));const exit=node('td',money(x.quote_value));if(x.valuation_basis==='usdc_balance')exit.append(node('small','Held in USDC'));tr.append(td,node('td',money(x.value)),exit,node('td',money(x.liquidity)));td=node('td',`${x.score}/100 · ${x.level}`,x.level);for(const f of x.flags)td.append(node('small',f.reason+' ['+f.evidence.join(', ')+']'));if(x.missing.length)td.append(node('small','Missing: '+x.missing.join(', ')));tr.append(td);a.append(tr)}$('planner').textContent=`Planner: ${r.planner} · Tools: ${r.tools.join(', ')||'none'}`;const f=clear('findings');for(const x of r.warnings)f.append(node('p',x,'high'));for(const x of r.findings)f.append(node('p',x.text+' '+x.evidence.join(', '),'finding'));const t=clear('timeline');for(const x of r.timeline){const link=node('a',x.signature.slice(0,18)+'…');link.href='https://explorer.solana.com/tx/'+encodeURIComponent(x.signature);link.target='_blank';link.rel='noopener';const p=node('p',`${x.block_time?new Date(x.block_time*1000).toLocaleString():'Unknown time'} · ${x.failed?'Failed':'Confirmed'} · `);p.append(link);t.append(p)}const ev=clear('evidence');for(const x of r.evidence){const d=node('details');d.append(node('summary',x.id+' · '+x.source),node('small',x.observed_at||'Synthetic fixture'));if(x.url&&x.url.startsWith('https://')){const l=node('a',' View source');l.href=x.url;l.target='_blank';l.rel='noopener';d.append(l)}d.append(node('pre',JSON.stringify(x.data,null,2)));ev.append(d)}}
async function refreshWatch() {
    const response = await api('watch');
    $('watchlist').textContent = 'Monitoring: ' + (response.wallets.join(', ') || 'none');
}

function setControlsBusy(busy, allowSaved = false) {
    $('wallet').disabled = busy;
    for (const button of document.querySelectorAll('button')) {
        button.disabled = busy && !(allowSaved && button.id === 'load');
    }
}

function errorMessage(error) {
    if (error.name === 'TimeoutError') return 'The dashboard request timed out.';
    return error.message;
}

async function action(message, fn, done = 'Ready.') {
    setControlsBusy(true);
    $('status').textContent = message;
    try {
        await fn();
        $('status').textContent = done;
    } catch (error) {
        $('status').textContent = errorMessage(error);
    } finally {
        setControlsBusy(false);
    }
}

function savedReport(wallet) {
    if (!wallet) throw new Error('Enter a public Solana wallet address.');
    return api('report/' + encodeURIComponent(wallet));
}

function showReport(report) {
    render(report);
    $('report').dataset.wallet = report.wallet;
}

function updateScanStatus(scan) {
    const elapsed = Math.floor((performance.now() - scan.startedAt) / 1_000);
    $('status').textContent = `Scanning wallet… ${elapsed}s elapsed.${scan.savedStatus}`;
}

async function showSavedDuringScan(scan) {
    try {
        const report = await savedReport(scan.wallet);
        if (activeScan !== scan) return;
        showReport(report);
        scan.savedStatus = ' Showing the latest saved report.';
    } catch (error) {
        if (activeScan !== scan) return;
        scan.savedStatus = error.status === 404 ? ' No saved report yet.' : ` ${errorMessage(error)}`;
    }
    updateScanStatus(scan);
}

$('scan').addEventListener('submit', async event => {
    event.preventDefault();
    if ($('wallet').disabled) return;
    const wallet = $('wallet').value.trim();
    if (!wallet) {
        $('status').textContent = 'Enter a public Solana wallet address.';
        return;
    }

    const reportPanel = $('report');
    reportPanel.hidden = reportPanel.dataset.wallet !== wallet;
    const scan = {
        wallet,
        startedAt: performance.now(),
        savedStatus: reportPanel.hidden ? '' : ' Showing the latest saved report.',
    };
    activeScan = scan;
    setControlsBusy(true, true);
    updateScanStatus(scan);
    const timer = setInterval(() => updateScanStatus(scan), 5_000);
    const saved = showSavedDuringScan(scan);
    try {
        const report = await api('scan', 'POST', {wallet}, SCAN_TIMEOUT_MS);
        activeScan = null;
        showReport(report);
        $('status').textContent = 'Live scan complete. Report saved.';
    } catch (error) {
        await saved;
        activeScan = null;
        $('status').textContent = error.name === 'TimeoutError'
            ? 'The live scan response timed out. Click Latest saved report to check for a completed scan.'
            : errorMessage(error);
    } finally {
        clearInterval(timer);
        setControlsBusy(false);
    }
});

$('demo').onclick = () => action('Loading the demo…', async () => showReport(await api('demo')));
$('watch').onclick = () => action('Adding wallet to monitoring…', async () => {
    await api('watch', 'POST', {wallet: $('wallet').value.trim()});
    await refreshWatch();
});
$('load').onclick = () => {
    if (activeScan) return showSavedDuringScan(activeScan);
    return action('Loading the saved report…', async () => {
        showReport(await savedReport($('wallet').value.trim()));
    }, 'Showing the latest saved report.');
};
$('stop').onclick = () => action('Removing wallet from monitoring…', async () => {
    await api('watch/' + encodeURIComponent($('wallet').value.trim()), 'DELETE');
    await refreshWatch();
});
api('health').then(health => {
    if (!$('status').textContent) {
        $('status').textContent = health.coingecko_configured
            ? 'Live CoinGecko key configured.'
            : 'CoinGecko key not configured. Demo is available.';
    }
    return refreshWatch();
}).catch(error => {
    if (!$('status').textContent) $('status').textContent = errorMessage(error);
});
