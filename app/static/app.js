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
function render(r){$('report').hidden=false;$('mode').textContent=r.mode==='demo'?'SYNTHETIC DEMO':'LIVE OBSERVATION';$('stamp').textContent=r.observed_at?new Date(r.observed_at).toLocaleString():'Not live data';const m=clear('metrics');for(const [label,v] of [['Known market value',r.priced_count||r.asset_count===0?money(r.known_value):'Unavailable'],['Comparable exit estimate',r.quoted_count?money(r.paired_quote_value):'Unavailable'],['Paired valuation gap',r.paired_market_value!=null&&r.paired_quote_value!=null?money(r.paired_market_value-r.paired_quote_value):'Unavailable']]){const x=node('div',null,'metric');x.append(node('span',label,'muted'),node('strong',v));m.append(x)}$('coverage').textContent=`${r.scanned_count}/${r.asset_count} assets scanned · ${r.priced_count} priced · ${r.quoted_count} paired exit estimates · ${r.wallet}`;const a=clear('assets');for(const x of r.assets){const tr=node('tr');let td=node('td',x.symbol);td.append(node('small',x.mint));const exit=node('td',money(x.quote_value));if(x.valuation_basis==='usdc_balance')exit.append(node('small','Held in USDC'));tr.append(td,node('td',money(x.value)),exit,node('td',money(x.liquidity)));td=node('td',`${x.score}/100 · ${x.level}`,x.level);for(const f of x.flags)td.append(node('small',f.reason+' ['+f.evidence.join(', ')+']'));if(x.missing.length)td.append(node('small','Missing: '+x.missing.join(', ')));tr.append(td);a.append(tr)}$('planner').textContent=`Planner: ${r.planner} · Tools: ${r.tools.join(', ')||'none'}`;const f=clear('findings');for(const x of r.warnings)f.append(node('p',x,'high'));for(const x of r.findings)f.append(node('p',x.text+' '+x.evidence.join(', '),'finding'));renderIncidentWindows(f,r.incident_windows||[]);renderTimeline(r.timeline);const ev=clear('evidence');for(const x of r.evidence){const d=node('details');d.id=x.id;d.append(node('summary',x.id+' · '+x.source),node('small',x.observed_at||'Synthetic fixture'));if(x.url&&x.url.startsWith('https://')){const l=node('a',' View source');l.href=x.url;l.target='_blank';l.rel='noopener';d.append(l)}d.append(node('pre',JSON.stringify(x.data,null,2)));ev.append(d)}}
function formatRawAmount(raw, decimals) {
    const negative = raw.startsWith('-');
    const digits = raw.replace(/^-/, '').padStart(decimals + 1, '0');
    const split = digits.length - decimals;
    const fraction = digits.slice(split).replace(/0+$/, '');
    return (negative ? '-' : '') + digits.slice(0, split) + (fraction ? '.' + fraction : '');
}

function evidenceLink(id, label) {
    const link = node('a', label);
    link.href = '#' + encodeURIComponent(id);
    link.onclick = () => document.getElementById(id)?.setAttribute('open', '');
    return link;
}

function renderIncidentWindows(container, windows) {
    for (const window of windows) {
        const panel = node('div', null, 'finding');
        const title = node('h3', `${window.symbol} liquidity-drop window`);
        const time = `${new Date(window.start).toLocaleString()} to ${new Date(window.end).toLocaleString()}`;
        const coverage = `${window.matches.length} asset matches among ${window.decoded_in_window} successful decoded transactions in the window. ${window.signature_count} recent signatures retrieved.`;
        panel.append(title, node('p', time, 'muted'), node('p', coverage));
        if (window.evidence.length) {
            const market = node('p');
            for (const [index, id] of window.evidence.entries()) {
                if (index) market.append(' · ');
                market.append(evidenceLink(id, id.endsWith(':previous') ? 'Previous reserves' : 'Current reserves'));
            }
            panel.append(market);
        }
        if (window.matches.length) {
            const matches = node('ul');
            for (const match of window.matches) {
                const item = node('li', `${new Date(match.block_time * 1000).toLocaleString()} · `);
                item.append(evidenceLink(match.evidence_id, match.signature.slice(0, 18) + '…'));
                matches.append(item);
            }
            panel.append(node('p', 'Wallet activity in the observation window'), matches);
        }
        container.append(panel);
    }
}

function transactionDetails(entry) {
    const details = entry.details;
    const panel = node('details');
    const classification = details.classification;
    const label = {transfer: 'Transfer', swap: 'Jupiter swap', unknown: 'Unknown'}[classification?.kind];
    panel.append(node('summary', label ? `Wallet activity · ${label}` : 'Wallet activity'));
    const roles = [];
    if (details.wallet_signed === true) roles.push('Signed by wallet');
    if (details.wallet_paid_fee === true) roles.push('Wallet paid the fee');
    if (details.wallet_signed === false && details.wallet_paid_fee === false) roles.push('Wallet referenced in transaction');
    if (!roles.length) roles.push('Wallet role unavailable');
    panel.append(node('p', roles.join(' · ')));

    const sol = details.sol_balance;
    if (sol) {
        panel.append(node('p', `SOL balance change ${formatRawAmount(sol.delta_lamports, 9)} SOL`));
    } else {
        panel.append(node('p', 'SOL balance change unavailable.', 'muted'));
    }
    if (details.wallet_paid_fee && details.fee_lamports !== null) {
        panel.append(node('p', `Network fee ${formatRawAmount(details.fee_lamports, 9)} SOL`));
    }

    if (details.token_changes?.length) {
        const tokens = node('ul');
        for (const change of details.token_changes) {
            const amount = formatRawAmount(change.delta_raw, change.decimals);
            tokens.append(node('li', `${amount} units of ${change.mint} · account ${change.account.slice(0, 8)}…`));
        }
        panel.append(tokens);
    }
    if (details.token_coverage !== 'complete') {
        panel.append(node('p', `Token balance coverage ${details.token_coverage}.`, 'muted'));
    }
    if (details.instructions.length) {
        const instructions = node('ul');
        for (const instruction of details.instructions) {
            const kind = instruction.type.replace(/[A-Z]/g, letter => ' ' + letter.toLowerCase());
            instructions.append(node('li', `${instruction.inner ? 'Inner' : 'Outer'} instruction ${instruction.index + 1} · ${kind}`));
        }
        panel.append(node('p', entry.failed ? 'Parsed instructions from failed transaction' : 'Parsed instructions'), instructions);
    }
    if (!details.inner_instructions_available) {
        panel.append(node('p', 'Inner instruction metadata unavailable.', 'muted'));
    }

    panel.append(evidenceLink(entry.details_evidence_id, 'View transaction evidence'));
    return panel;
}

function renderTimeline(entries) {
    const timeline = clear('timeline');
    if (!entries.length) return;
    timeline.append(node('h3', 'Recent wallet transactions'));
    for (const entry of entries) {
        const link = node('a', entry.signature.slice(0, 18) + '…');
        link.href = 'https://explorer.solana.com/tx/' + encodeURIComponent(entry.signature);
        link.target = '_blank';
        link.rel = 'noopener';
        const time = entry.block_time == null ? 'Unknown time' : new Date(entry.block_time * 1000).toLocaleString();
        const summary = node('p', `${time} · ${entry.failed ? 'Failed' : 'Confirmed'} · `);
        summary.append(link);
        if (entry.details_status === 'unavailable') summary.append(node('small', ' · Details unavailable', 'muted'));
        if (entry.details_status === 'not_requested') summary.append(node('small', ' · Signature only', 'muted'));
        timeline.append(summary);
        if (entry.details) timeline.append(transactionDetails(entry));
    }
}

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
