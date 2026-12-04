import asyncio
import json
from datetime import datetime

import httpx
import pytest

from app.core import Sources
from app.forensics import JUPITER_V6_PROGRAM, SYSTEM_PROGRAM, TOKEN_PROGRAMS, decode_transaction
from app.incidents import liquidity_windows


WALLET = 'fixture-wallet'
MINT = 'fixture-token'
SIGNATURE = 'fixture-signature'


def token_row(index, raw, owner=WALLET):
    row = {'accountIndex': index, 'mint': MINT, 'uiTokenAmount': {'amount': str(raw), 'decimals': 6}}
    if owner is not None:
        row['owner'] = owner
    return row


def transaction():
    def transfer(program, kind, **info):
        return {'programId': program, 'parsed': {'type': kind, 'info': info}}

    return {
        'version': 0,
        'slot': 100,
        'transaction': {
            'signatures': [SIGNATURE],
            'message': {
                'accountKeys': [
                    {'pubkey': WALLET, 'signer': True},
                    {'pubkey': 'fixture-owned-account', 'signer': False, 'source': 'lookupTable'},
                    {'pubkey': 'fixture-other-account', 'signer': False},
                ],
                'instructions': [
                    transfer(SYSTEM_PROGRAM, 'transfer', source=WALLET, destination='fixture-recipient'),
                    transfer('fixture-unrecognized-program', 'transfer', source=WALLET),
                ],
            },
        },
        'meta': {
            'err': None,
            'fee': 5000,
            'preBalances': [15000, 1, 1],
            'postBalances': [9999, 1, 1],
            'preTokenBalances': [token_row(1, 9007199254740994)],
            'postTokenBalances': [token_row(1, 9007199254740993), token_row(2, 1, 'fixture-other-owner')],
            'innerInstructions': [{'index': 0, 'instructions': [
                transfer(TOKEN_PROGRAMS[1], 'transferChecked', source='fixture-owned-account',
                         destination='fixture-other-account', authority='fixture-authority')
            ]}],
        },
    }


def test_decodes_versioned_wallet_roles_and_exact_deltas():
    detail = decode_transaction(transaction(), WALLET)
    assert detail['wallet_signed'] and detail['wallet_paid_fee']
    assert detail['fee_lamports'] == '5000'
    assert detail['sol_balance']['delta_lamports'] == '-5001'
    assert detail['token_coverage'] == 'complete'
    assert detail['token_changes'] == [{
        'account': 'fixture-owned-account', 'mint': MINT, 'decimals': 6,
        'pre_raw': '9007199254740994', 'post_raw': '9007199254740993', 'delta_raw': '-1',
    }]
    assert [(action['type'], action['inner']) for action in detail['instructions']] == [
        ('transfer', False), ('transferChecked', True),
    ]


def test_missing_ownership_is_partial_and_account_creation_and_closure_are_observed():
    result = transaction()
    meta = result['meta']
    meta['preTokenBalances'] = [token_row(1, 10), token_row(2, 100, None)]
    meta['postTokenBalances'] = [token_row(2, 99)]
    detail = decode_transaction(result, WALLET)
    assert detail['token_coverage'] == 'partial'
    assert [(row['account'], row['delta_raw']) for row in detail['token_changes']] == [
        ('fixture-owned-account', '-10'),
    ]

    meta['preTokenBalances'] = []
    detail = decode_transaction(result, WALLET)
    assert detail['token_coverage'] == 'complete'
    assert detail['token_changes'][0]['delta_raw'] == '99'

    del meta['preTokenBalances']
    detail = decode_transaction(result, WALLET)
    assert detail['token_coverage'] == 'unavailable' and detail['token_changes'] is None


@pytest.mark.parametrize('failed, observed_balance, expected', [
    (False, 9999, 'transfer'), (False, 10000, 'unknown'), (True, 9999, 'unknown'),
])
def test_direct_sol_transfer_accounts_for_fee(failed, observed_balance, expected):
    fixture = transaction()
    instructions = fixture['transaction']['message']['instructions']
    del instructions[1:]
    instructions[0]['parsed']['info']['lamports'] = 1
    fixture['meta'].update(innerInstructions=[], preTokenBalances=[], postTokenBalances=[],
                           postBalances=[observed_balance, 1, 1], err='fixture-error' if failed else None)
    result = decode_transaction(fixture, WALLET)['classification']
    assert result['kind'] == expected
    if expected == 'transfer':
        assert result['amount_raw'] == '1' and result['unit'] == 'lamports'


def test_direct_token_transfer_requires_matching_wallet_account_change():
    fixture = transaction()
    message = fixture['transaction']['message']
    inner = fixture['meta']['innerInstructions'][0]['instructions'][0]
    inner['parsed']['info']['tokenAmount'] = {'amount': '1', 'decimals': 6}
    inner['parsed']['info']['mint'] = MINT
    message['instructions'] = [inner]
    fixture['meta'].update(innerInstructions=[], postBalances=[10000, 1, 1])
    result = decode_transaction(fixture, WALLET)['classification']
    assert result['kind'] == 'transfer' and result['unit'] == MINT

    inner['parsed']['info']['tokenAmount']['amount'] = '2'
    assert decode_transaction(fixture, WALLET)['classification']['kind'] == 'unknown'


def test_jupiter_route_requires_both_related_balance_changes_and_inner_legs():
    fixture = transaction()
    message = fixture['transaction']['message']
    source, destination = [account['pubkey'] for account in message['accountKeys'][1:]]
    # Discriminator for the documented v6 route instruction, followed by fixture bytes.
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    number = int.from_bytes(bytes.fromhex('e517cb977ae3ad2a') + b'\x01', 'big')
    encoded = ''
    while number:
        number, remainder = divmod(number, 58)
        encoded = alphabet[remainder] + encoded

    message['instructions'] = [{'programId': JUPITER_V6_PROGRAM, 'data': encoded,
                                'accounts': [TOKEN_PROGRAMS[0], WALLET, source, destination]}]
    meta = fixture['meta']
    meta['postTokenBalances'][1] = {**token_row(2, 2), 'mint': 'fixture-output-mint'}
    actions = meta['innerInstructions'][0]['instructions']
    actions[0]['parsed']['info']['destination'] = 'fixture-pool'
    actions.append({'programId': TOKEN_PROGRAMS[0], 'parsed': {'type': 'transfer',
                    'info': {'source': 'fixture-pool', 'destination': destination}}})
    classification = decode_transaction(fixture, WALLET)['classification']
    assert classification['kind'] == 'swap' and classification['instruction'] == 'route'

    actions.pop()
    assert decode_transaction(fixture, WALLET)['classification']['kind'] == 'unknown'
    actions.append({'programId': TOKEN_PROGRAMS[0], 'parsed': {'type': 'transfer',
                    'info': {'source': 'fixture-pool', 'destination': destination}}})
    message['instructions'].append({'programId': SYSTEM_PROGRAM})
    assert decode_transaction(fixture, WALLET)['classification']['kind'] == 'unknown'


def test_liquidity_window_links_only_matching_successful_activity_in_bounds():
    start = '2026-12-05T11:00:00+00:00'
    end = '2026-12-05T11:10:00+00:00'
    moment = int(datetime.fromisoformat(start).timestamp())
    flag_refs = [f'{MINT}:market', f'{MINT}:previous']
    assets = [{'mint': MINT, 'symbol': 'FIXTURE', 'flags': [{'code': 'LIQUIDITY_DROP', 'evidence': flag_refs}]}]
    ledger = [{'id': flag_refs[0], 'observed_at': end}, {'id': flag_refs[1], 'data': {'observed_at': start}}]

    def row(signature, time, mint=MINT, failed=False):
        evidence_id = f'tx:{signature}:details'
        ledger.append({'id': evidence_id})
        details = {'token_changes': [{'mint': mint}], 'classification': {'kind': 'unknown'}}
        return {'signature': signature, 'block_time': time, 'failed': failed,
                'details': details, 'details_evidence_id': evidence_id}

    timeline = [row('match', moment), row('other-asset', moment, 'fixture-other'),
                row('early', moment - 1), row('late', moment + 601),
                row('failed', moment, failed=True), row('unknown-time', None)]
    [window] = liquidity_windows(assets, timeline, ledger, 'fixture-native')
    assert (window['start'], window['end']) == (start, end)
    assert window['signature_count'] == 6 and window['decoded_in_window'] == 2
    assert [match['signature'] for match in window['matches']] == ['match']
    assert window['evidence'] == flag_refs and window['matches'][0]['evidence_id'] == 'tx:match:details'


def test_recent_timeline_status_evidence_and_rpc_budget():
    signatures = [SIGNATURE, 'fixture-unavailable', 'fixture-mismatched'] + [f'fixture-{i}' for i in range(10)]
    calls = []

    def handle(request):
        body = json.loads(request.content)
        if body['method'] == 'getSignaturesForAddress':
            assert body['params'] == [WALLET, {'limit': 10, 'commitment': 'confirmed'}]
            result = [{'signature': signature, 'slot': 100 - i, 'blockTime': None,
                       'err': {'InstructionError': [0, 'Custom']} if i == 1 else None}
                      for i, signature in enumerate(signatures)]
        else:
            assert body['method'] == 'getTransaction'
            signature, options = body['params']
            calls.append(signature)
            assert options == {'commitment': 'confirmed', 'encoding': 'jsonParsed',
                               'maxSupportedTransactionVersion': 0}
            result = None if signature == 'fixture-unavailable' else transaction()
        return httpx.Response(200, json={'result': result})

    async def read():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            source = Sources(client)
            return await source.transactions(WALLET), source.evidence

    timeline, evidence = asyncio.run(read())
    assert set(calls) == set(signatures[:3]) and len(calls) == 3
    assert len(timeline) == 10 and timeline[1]['failed']
    assert [row['details_status'] for row in timeline[:4]] == [
        'available', 'unavailable', 'unavailable', 'not_requested',
    ]
    assert timeline[1]['details'] is None and timeline[2]['details_evidence_id'] is None
    proof = {item['id']: item for item in evidence}[timeline[0]['details_evidence_id']]
    assert proof['data']['wallet'] == WALLET and proof['data']['sol_balance']['delta_lamports'] == '-5001'
    assert proof['observed_at'] and proof['url'].endswith(SIGNATURE)
