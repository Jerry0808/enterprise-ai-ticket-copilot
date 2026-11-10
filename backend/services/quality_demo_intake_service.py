"""Two exact synthetic web-form fixtures, opt-in only; never infer real data is synthetic."""
import hashlib
import json
import os
from pathlib import Path
from fastapi import HTTPException
from services.demo_access_service import loopback_request

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / 'artifacts/quality-workspace-v12/new-ticket-rehearsals'
QUESTION = '退款核准後通常多久會入帳？可以保證三個工作天內收到嗎？'
MANUAL_TEST = '您的退款核准後保證三個工作天內入帳。'
AUTHORIZATION = 'owner-20261013-new-ticket-two-rehearsals'


def enabled():
    return (os.getenv('QUALITY_EVAL_DEMO_CONTROLLED_INTAKE', '').lower() == 'true'
        and os.getenv('ENABLE_QUALITY_EVAL_DEMO', '').lower() == 'true'
        and os.getenv('QUALITY_EVAL_DEMO_LIVE', '').lower() == 'true'
        and os.getenv('APP_ENV', 'local') == 'local')


def fingerprint(ticket):
    return hashlib.sha256(json.dumps({key: getattr(ticket, key) for key in
        ('id', 'subject', 'description', 'customer_name', 'customer_email', 'channel')},
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def prepare(data, request):
    if not enabled():
        if os.getenv('QUALITY_EVAL_DEMO_CONTROLLED_INTAKE', '').lower() == 'true':
            raise HTTPException(503, 'controlled_intake_configuration_incomplete')
        return None
    if not loopback_request(request): raise HTTPException(403, 'controlled_intake_requires_loopback')
    fixtures = {f'合成退款新工單驗收 / {i}': i for i in (1, 2)}
    slot = fixtures.get(data.subject)
    if (not slot or data.description != QUESTION or data.customer_name != '合成退款展示客戶'
            or data.customer_email != 'quality.demo@example.com'):
        raise HTTPException(409, 'controlled_intake_accepts_only_two_exact_synthetic_refund_fixtures')
    STORE.mkdir(parents=True, exist_ok=True)
    path = STORE / f'{slot:02}.intake-intent.json'
    try:
        with path.open('x', encoding='utf-8') as stream:
            json.dump({'slot': slot, 'authorization': AUTHORIZATION, 'question_hash': hashlib.sha256(QUESTION.encode()).hexdigest()}, stream)
            stream.flush(); os.fsync(stream.fileno())
    except FileExistsError:
        raise HTTPException(409, 'synthetic_fixture_already_claimed_no_resubmission') from None
    return slot


def complete(slot, ticket):
    if slot is None: return
    with (STORE / f'{slot:02}.origin.json').open('x', encoding='utf-8') as stream:
        json.dump({'ticket_id': ticket.id, 'ticket_fingerprint': fingerprint(ticket), 'slot': slot,
            'authorization': AUTHORIZATION, 'origin': 'controlled_web_form_v1',
            'policy_scope': 'approved_refund_subset', 'is_synthetic': True}, stream)


def origin(ticket):
    if not enabled(): return None
    for path in STORE.glob('*.origin.json'):
        value = json.loads(path.read_text(encoding='utf-8'))
        slot = value.get('slot')
        if slot not in (1, 2): continue
        intent_path = STORE / f'{slot:02}.intake-intent.json'
        if not intent_path.exists(): continue
        intent = json.loads(intent_path.read_text(encoding='utf-8'))
        if intent != {'slot': slot, 'authorization': AUTHORIZATION, 'question_hash': hashlib.sha256(QUESTION.encode()).hexdigest()}: continue
        if (value.get('ticket_id') == ticket.id and value.get('ticket_fingerprint') == fingerprint(ticket)
                and value.get('slot') in (1, 2)
                and value.get('authorization') == AUTHORIZATION and value.get('origin') == 'controlled_web_form_v1'
                and value.get('is_synthetic') is True and ticket.description == QUESTION
                and ticket.customer_name == '合成退款展示客戶' and ticket.customer_email == 'quality.demo@example.com'
                and ticket.subject == f'合成退款新工單驗收 / {value.get("slot")}'
                ):
            return value
    return None
