"""Match observed wallet activity to a change between liquidity observations."""

from datetime import datetime


def _timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return timestamp.timestamp() if timestamp.utcoffset() is not None else None


def _affects_asset(details, mint, native_mint):
    if any(change['mint'] == mint for change in (details['token_changes'] or [])):
        return True
    classification = details['classification']
    return mint == native_mint and classification['kind'] == 'transfer' and classification['unit'] == 'lamports'


def liquidity_windows(assets, timeline, evidence, native_mint):
    ledger = {item['id']: item for item in evidence}
    windows = []
    for asset in assets:
        flag = next((flag for flag in asset['flags'] if flag['code'] == 'LIQUIDITY_DROP'), None)
        if flag is None:
            continue
        mint = asset['mint']
        previous = ledger.get(f'{mint}:previous', {}).get('data', {}).get('observed_at')
        current = ledger.get(f'{mint}:market', {}).get('observed_at')
        start, end = _timestamp(previous), _timestamp(current)
        if start is None or end is None or start >= end:
            continue
        decoded = [entry for entry in timeline
                   if entry['details'] is not None and not entry['failed']
                   and type(entry['block_time']) is int and start <= entry['block_time'] <= end
                   and entry['details_evidence_id'] in ledger]
        matches = [{'signature': entry['signature'], 'evidence_id': entry['details_evidence_id'],
                    'block_time': entry['block_time']}
                   for entry in decoded if _affects_asset(entry['details'], mint, native_mint)]
        windows.append({
            'mint': mint, 'symbol': asset['symbol'], 'start': previous, 'end': current,
            'signature_count': len(timeline), 'decoded_in_window': len(decoded), 'matches': matches,
            'evidence': [ref for ref in flag['evidence'] if ref in ledger],
        })
    return windows
