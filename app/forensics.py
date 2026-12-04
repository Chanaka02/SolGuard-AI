"""Extract wallet observations from Solana's parsed transaction metadata."""

from hashlib import sha256

from .encoding import decode_base58

SYSTEM_PROGRAM = '11111111111111111111111111111111'
COMPUTE_BUDGET_PROGRAM = 'ComputeBudget111111111111111111111111111111'
MEMO_PROGRAM = 'MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr'
ASSOCIATED_TOKEN_PROGRAM = 'ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL'
JUPITER_V6_PROGRAM = 'JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4'
TOKEN_PROGRAMS = (
    'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
    'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb',
)
SYSTEM_ACTIONS = {'transfer', 'transferWithSeed'}
TOKEN_TRANSFERS = {'transfer', 'transferChecked'}
TOKEN_ACTIONS = TOKEN_TRANSFERS | {'approve', 'approveChecked', 'revoke', 'setAuthority'}
ACCOUNT_FIELDS = ('source', 'destination', 'account', 'authority', 'owner', 'delegate',
                  'multisigAuthority', 'newAuthority')
# Source and destination token-account positions in Jupiter's v6 instruction parser IDL.
_JUPITER_ROUTES = {
    sha256(f'global:{name}'.encode()).digest()[:8]: (name, source, destination)
    for name, source, destination in (
        ('route', 2, 3), ('exact_out_route', 2, 3),
        ('shared_accounts_route', 3, 6), ('shared_accounts_exact_out_route', 3, 6),
    )
}


def _account_address(accounts, index):
    if type(index) is not int or not 0 <= index < len(accounts):
        raise ValueError('Invalid token account index')
    return accounts[index]['pubkey']


def _token_changes(meta, accounts, wallet):
    pre_rows = meta.get('preTokenBalances')
    post_rows = meta.get('postTokenBalances')
    owned = {
        _account_address(accounts, row['accountIndex'])
        for row in (pre_rows or []) + (post_rows or [])
        if row.get('owner') == wallet
    }
    if pre_rows is None or post_rows is None:
        return None, 'unavailable', owned

    pre = {(row['accountIndex'], row['mint']): row for row in pre_rows}
    post = {(row['accountIndex'], row['mint']): row for row in post_rows}
    coverage = 'complete'
    changes = []
    for key in sorted(pre.keys() | post.keys()):
        before = pre.get(key)
        after = post.get(key)
        rows = [row for row in (before, after) if row is not None]
        owners = {row.get('owner') for row in rows}
        if None in owners or (wallet in owners and len(owners) != 1):
            coverage = 'partial'
            continue
        if wallet not in owners:
            continue

        decimals = rows[0]['uiTokenAmount']['decimals']
        if type(decimals) is not int or not 0 <= decimals <= 255:
            raise ValueError('Invalid token decimals')
        if any(row['uiTokenAmount']['decimals'] != decimals for row in rows):
            coverage = 'partial'
            continue
        before_raw = int(before['uiTokenAmount']['amount']) if before else 0
        after_raw = int(after['uiTokenAmount']['amount']) if after else 0
        if before_raw < 0 or after_raw < 0:
            raise ValueError('Invalid token balance')
        if before_raw != after_raw:
            index, mint = key
            changes.append({
                'account': _account_address(accounts, index), 'mint': mint, 'decimals': decimals,
                'pre_raw': str(before_raw), 'post_raw': str(after_raw),
                'delta_raw': str(after_raw - before_raw),
            })
    return changes, coverage, owned


def _instructions(message, meta, related_accounts):
    groups = [(index, [instruction], False)
              for index, instruction in enumerate(message['instructions'])]
    groups += [(group['index'], group['instructions'], True)
               for group in (meta.get('innerInstructions') or [])]
    observations = []
    for index, instructions, inner in sorted(groups, key=lambda group: (group[0], group[2])):
        for instruction in instructions:
            program = instruction['programId']
            if program != SYSTEM_PROGRAM and program not in TOKEN_PROGRAMS:
                continue
            parsed = instruction.get('parsed') or {}
            kind = parsed.get('type')
            supported = SYSTEM_ACTIONS if program == SYSTEM_PROGRAM else TOKEN_ACTIONS
            if kind not in supported:
                continue
            info = parsed['info']
            accounts = {field: info[field] for field in ACCOUNT_FIELDS
                        if isinstance(info.get(field), str)}
            if related_accounts.isdisjoint(accounts.values()):
                continue
            observations.append({'type': kind, 'program': program, 'index': index,
                                 'inner': inner, 'accounts': accounts})
    return observations


def _direct_transfer(instruction, index, detail, wallet):
    program = instruction['programId']
    parsed = instruction.get('parsed') or {}
    kind = parsed.get('type')
    info = parsed.get('info') or {}
    source = info.get('source')
    destination = info.get('destination')
    sol = detail['sol_balance']
    fee = detail['fee_lamports'] if detail['wallet_paid_fee'] else '0'
    if not source or not destination or source == destination or sol is None or fee is None:
        return None
    sol_excluding_fee = int(sol['delta_lamports']) + int(fee)

    if program == SYSTEM_PROGRAM and kind in SYSTEM_ACTIONS:
        amount = info.get('lamports')
        direction = int(destination == wallet) - int(source == wallet)
        if not direction or type(amount) is not int or amount <= 0:
            return None
        if detail['token_changes'] or sol_excluding_fee != direction * amount:
            return None
        unit = 'lamports'
    elif program in TOKEN_PROGRAMS and kind in TOKEN_TRANSFERS:
        amount = info.get('amount', (info.get('tokenAmount') or {}).get('amount'))
        if not isinstance(amount, str) or not amount.isascii() or not amount.isdecimal() or int(amount) <= 0:
            return None
        amount = int(amount)
        expected = {source: -amount, destination: amount}
        changes = detail['token_changes']
        if sol_excluding_fee or not changes or len({change['mint'] for change in changes}) != 1:
            return None
        if any(expected.get(change['account']) != int(change['delta_raw']) for change in changes):
            return None
        unit = changes[0]['mint']
        if info.get('mint', unit) != unit:
            return None
    else:
        return None

    return {'kind': 'transfer', 'instruction_index': index, 'program': program, 'instruction': kind,
            'source': source, 'destination': destination, 'amount_raw': str(amount), 'unit': unit}


def _jupiter_swap(instruction, index, detail):
    encoded = instruction.get('data')
    if not isinstance(encoded, str) or not 8 <= len(encoded) <= 1700:
        return None
    try:
        route = _JUPITER_ROUTES.get(decode_base58(encoded)[:8])
    except ValueError:
        return None
    if route is None:
        return None
    name, source_index, destination_index = route
    accounts = instruction.get('accounts') or []
    if len(accounts) <= destination_index:
        return None
    source, destination = accounts[source_index], accounts[destination_index]
    changes = {change['account']: change for change in detail['token_changes']}
    if len(detail['token_changes']) != 2 or source == destination or set(changes) != {source, destination}:
        return None
    sent, received = changes[source], changes[destination]
    if sent['mint'] == received['mint'] or not int(sent['delta_raw']) < 0 < int(received['delta_raw']):
        return None
    inner = [item for item in detail['instructions'] if item['inner'] and item['index'] == index
             and item['program'] in TOKEN_PROGRAMS and item['type'] in TOKEN_TRANSFERS]
    if not any(item['accounts'].get('source') == source for item in inner):
        return None
    if not any(item['accounts'].get('destination') == destination for item in inner):
        return None
    return {'kind': 'swap', 'instruction_index': index, 'program': JUPITER_V6_PROGRAM,
            'instruction': name, 'source': source, 'destination': destination}


def _classification(message, meta, detail, wallet):
    unknown = {'kind': 'unknown'}
    if 'err' not in meta or meta['err'] is not None or detail['token_coverage'] != 'complete':
        return unknown
    if not detail['inner_instructions_available']:
        return unknown
    actions = [(index, instruction) for index, instruction in enumerate(message['instructions'])
               if instruction['programId'] not in (COMPUTE_BUDGET_PROGRAM, MEMO_PROGRAM)]
    route_actions = [(index, instruction) for index, instruction in actions
                     if instruction['programId'] != ASSOCIATED_TOKEN_PROGRAM
                     or (instruction.get('parsed') or {}).get('type') not in ('create', 'createIdempotent')]
    if len(route_actions) == 1 and route_actions[0][1]['programId'] == JUPITER_V6_PROGRAM:
        index, instruction = route_actions[0]
        return _jupiter_swap(instruction, index, detail) or unknown
    if len(actions) == 1 and not any(group['instructions'] for group in meta['innerInstructions']):
        index, instruction = actions[0]
        return _direct_transfer(instruction, index, detail, wallet) or unknown
    return unknown


def decode_transaction(result, wallet):
    message = result['transaction']['message']
    meta = result['meta']
    accounts = message['accountKeys']
    index = next((i for i, account in enumerate(accounts) if account['pubkey'] == wallet), None)
    sol_balance = None
    pre = meta.get('preBalances')
    post = meta.get('postBalances')
    if index is not None and pre is not None and post is not None and index < min(len(pre), len(post)):
        before, after = pre[index], post[index]
        if type(before) is int and type(after) is int and min(before, after) >= 0:
            sol_balance = {'pre_lamports': str(before), 'post_lamports': str(after),
                           'delta_lamports': str(after - before)}
    changes, coverage, owned = _token_changes(meta, accounts, wallet)
    fee = meta.get('fee')
    detail = {
        'version': result.get('version'),
        'wallet_signed': accounts[index]['signer'] if index is not None else None,
        'wallet_paid_fee': index == 0 if index is not None else None,
        'fee_lamports': str(fee) if type(fee) is int and fee >= 0 else None,
        'sol_balance': sol_balance,
        'token_changes': changes,
        'token_coverage': coverage,
        'instructions': _instructions(message, meta, owned | {wallet}),
        'inner_instructions_available': meta.get('innerInstructions') is not None,
    }
    detail['classification'] = _classification(message, meta, detail, wallet)
    return detail
