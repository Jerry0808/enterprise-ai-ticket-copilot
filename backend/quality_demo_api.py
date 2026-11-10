"""Opt-in V1.2 demo bridge; no old quality router, DB writes or automatic triggers."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, select

from database import get_session
from models import Ticket
from document_rag_models import KnowledgeChunk, KnowledgeDocument, TicketKnowledgeChunk, DocumentRagDraft
from draft_tools_api import checked_draft
from services import quality_demo_intake_service as intake

router = APIRouter(prefix='/quality-demo', tags=['Opt-in V1.2 demo'])
ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / 'experiments/evaluator-optimizer-v1'
STORE = ROOT / 'artifacts/quality-workspace-v12'
BOOT = uuid.uuid4().hex
LOCK = threading.Lock()
DEFAULT_PROMPT = 'azure_transport_v1_2_1'
OMISSION_PROMPT = 'azure_omission_guidance_1'
OMISSION_AUTHORIZATION = 'owner-20261013-omission-final-three-calls'


def selected_prompt():
    version = os.getenv('QUALITY_EVAL_DEMO_PROMPT_VERSION', DEFAULT_PROMPT)
    if version not in (DEFAULT_PROMPT, OMISSION_PROMPT):
        raise HTTPException(409, 'unknown_evaluator_prompt_version')
    return version
ACTIVE: set[str] = set()
AUTHORIZATIONS = STORE / 'ticket-authorizations.json'


def ticket_fingerprint(ticket):
    return sha(json.dumps({key: getattr(ticket, key) for key in
        ('id', 'subject', 'description', 'customer_name', 'customer_email', 'channel')},
        ensure_ascii=False, sort_keys=True))


def ticket_snapshot(session, ticket_id, draft_id=None):
    """Server-owned authorization and immutable generation provenance; no model calls."""
    ticket = session.get(Ticket, ticket_id)
    if not ticket: raise HTTPException(404, 'ticket_not_found')
    draft = session.exec(select(DocumentRagDraft).where(DocumentRagDraft.ticket_id == ticket_id)
        .order_by(DocumentRagDraft.generated_at.desc(), DocumentRagDraft.id.desc())).first()
    if draft_id:
        checked_draft(session, ticket_id, draft_id)
        if not draft or draft.id != draft_id: raise HTTPException(409, 'draft_is_not_current')
    if not draft: raise HTTPException(409, 'saved_ai_draft_required')
    checked_draft(session, ticket_id, draft.id)
    allowed = {int(x) for x in os.getenv('QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS', '').split(',') if x.strip().isdigit()}
    controlled = intake.origin(ticket)
    if ticket_id not in allowed and not controlled: raise HTTPException(409, 'ticket_not_in_synthetic_allowlist')
    registrations = read(AUTHORIZATIONS) if AUTHORIZATIONS.exists() else {}
    approval = registrations.get(str(ticket_id), {})
    if not controlled and not (approval.get('is_synthetic') is True and approval.get('owner_confirmed') is True
            and approval.get('policy_scope') == 'approved_refund_subset'
            and approval.get('ticket_fingerprint') == ticket_fingerprint(ticket)
            and approval.get('draft_id') == str(draft.id)
            and approval.get('retrieval_run_id') == str(draft.retrieval_run_id)
            and approval.get('internal_hash') == sha(draft.internal_reply)
            and approval.get('customer_hash') == sha(draft.customer_reply)):
        raise HTTPException(409, 'synthetic_refund_snapshot_not_owner_authorized')
    rows = session.exec(select(TicketKnowledgeChunk.source_label, KnowledgeChunk.source_chunk_key,
        KnowledgeChunk.content_hash, KnowledgeChunk.content, KnowledgeDocument.version, KnowledgeDocument.file_hash)
        .join(KnowledgeChunk, KnowledgeChunk.id == TicketKnowledgeChunk.chunk_id)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(TicketKnowledgeChunk.retrieval_run_id == draft.retrieval_run_id)).all()
    cited = set(re.findall(r'\[(S\d+)\]', draft.internal_reply))
    accepted = {c['chunk_id']: c for p in read(EXPERIMENT / 'POLICY_BASELINE_V1.json')['approved_policies'] for c in p['accepted_chunks']}
    sources = []
    for label, key, content_hash, content, version, pdf_hash in rows:
        if label not in cited: continue
        reference = accepted.get(key)
        if not reference or (content_hash != reference['content_sha256'] or sha(content) != content_hash
                             or version != '2.0.0' or pdf_hash != reference['pdf_hash']):
            raise HTTPException(409, 'original_rag_source_incompatible_with_frozen_policy')
        sources.append({'source_label': label, 'chunk_id': key, 'content_hash': content_hash, 'version': version})
    if not cited or cited != {s['source_label'] for s in sources} or len(sources) != len(cited):
        raise HTTPException(409, 'original_rag_source_mapping_invalid')
    if controlled:
        if not draft.model.lower().startswith('gemini') or ticket.ai_suggested_reply != draft.customer_reply:
            raise HTTPException(409, 'controlled_intake_requires_original_gemini_draft')
        binding = intake.STORE / f'{controlled["slot"]:02}.draft-binding.json'
        expected = {'ticket_id': ticket_id, 'draft_id': str(draft.id), 'retrieval_run_id': str(draft.retrieval_run_id),
                    'internal_hash': sha(draft.internal_reply), 'customer_hash': sha(draft.customer_reply)}
        with LOCK:
            if not binding.exists(): write_new(binding, expected)
            elif read(binding) != expected: raise HTTPException(409, 'controlled_generation_changed_requires_review')
    return ticket, draft, sources


def enabled():
    return os.getenv('ENABLE_QUALITY_EVAL_DEMO', '').lower() == 'true'


def guard(request: Request):
    if not enabled(): raise HTTPException(404, 'Quality demo disabled')
    # Existing global session middleware still applies. Never expose experiment
    # records on a cloud deployment, even if somebody sets the flag accidentally.
    try:
        direct_local = request.client and ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        direct_local = False
    if (os.getenv('APP_ENV', 'local') != 'local' or not direct_local
            or request.url.hostname not in ('127.0.0.1', 'localhost', '::1')
            or any(h in request.headers for h in ('forwarded', 'x-forwarded-for', 'x-forwarded-host'))):
        raise HTTPException(403, 'Local demo only')
    if request.method == 'POST':
        origin = request.headers.get('origin')
        allowed = {'http://127.0.0.1:5173', 'http://localhost:5173', str(request.base_url).rstrip('/')}
        allowed.update(x.strip() for x in os.getenv('CORS_ORIGINS', '').split(',') if x.strip())
        if origin and origin not in allowed: raise HTTPException(403, 'Origin rejected')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_new(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['replay', 'live'] = 'replay'
    case_id: Literal['C002', 'C008'] | None = None
    ticket_id: int | None = Field(default=None, gt=0)
    draft_id: uuid.UUID | None = None
    text: str | None = Field(default=None, min_length=1, max_length=12000)
    evaluation_target_type: Literal['ai_original', 'human_edit', 'manual_test'] = 'human_edit'


def public(job, session=None):
    directory = STORE / job['id']
    outcome = directory / 'outcome.json'
    data = {'id': job['id'], 'mode': job['mode'], 'case_id': job.get('case_id'),
            'ticket_id': job.get('ticket_id'), 'draft_id': job.get('draft_id'),
            'retrieval_run_id': job.get('retrieval_run_id'), 'text': job['text'],
            'draft_hash': sha(job['text']), 'created_at': job['as_of'],
            'evaluated_text_hash': sha(job['text']), 'draft_revision': job.get('draft_revision'),
            'evaluation_target_type': job.get('evaluation_target_type', 'synthetic_fixture'),
            'version': job.get('prompt_version', DEFAULT_PROMPT), 'operation': job['operation']}
    if session is not None and job.get('ticket_id'):
        latest = session.exec(select(DocumentRagDraft.id).where(DocumentRagDraft.ticket_id == job['ticket_id'])
            .order_by(DocumentRagDraft.generated_at.desc(), DocumentRagDraft.id.desc())).first()
        ticket = session.get(Ticket, job['ticket_id'])
        data['snapshot_stale'] = (not ticket or str(latest) != job['draft_id']
                                  or ticket_fingerprint(ticket) != job.get('ticket_fingerprint'))
    if outcome.exists(): data.update(read(outcome))
    elif job['id'] in ACTIVE and job['boot'] == BOOT: data['status'] = 'running'
    else: data.update(status='failed', error_code='interrupted_unknown_outcome_no_retry')
    # Only validated public results; do not expose raw SDK responses or paths.
    result = data.get('result')
    if not result and data.get('status') == 'failed' and (directory / 'partial.json').exists():
        result = data['result'] = read(directory / 'partial.json')
    if result:
        context = result.pop('context', None)
        if context:
            data['evidence_context_hash'] = context['evidence_context_hash']
            result['policies'] = context['approved_policies']
            result['generation_sources'] = context['generation_sources']
    return data


def get_job(identifier):
    try: identifier = str(uuid.UUID(identifier))
    except ValueError: raise HTTPException(404, 'Execution not found') from None
    path = STORE / identifier / 'job.json'
    if not path.exists(): raise HTTPException(404, 'Execution not found')
    return read(path)


def launch(job):
    STORE.mkdir(parents=True, exist_ok=True)
    # One worker across processes; a crash leaves a deliberate manual-recovery
    # lock, never an automatic retry of an uncertain paid request.
    try: (STORE / 'active.lock').mkdir()
    except FileExistsError: raise HTTPException(409, 'Another operation is running or requires recovery') from None
    directory = STORE / job['id']
    job['job_directory'] = str(directory)
    try:
        directory.mkdir()
        write_new(directory / 'job.json', job)
    except Exception:
        (STORE / 'active.lock').rmdir()
        raise
    ACTIVE.add(job['id'])
    def run():
        try:
            with (directory / 'worker.log').open('xb') as log:
                result = subprocess.run([sys.executable, '-B', str(EXPERIMENT / 'workspace_worker.py'),
                    '--job', str(directory / 'job.json'), '--ledger', str(STORE / (OMISSION_AUTHORIZATION if job.get('authorization_id') == OMISSION_AUTHORIZATION else intake.AUTHORIZATION if job.get('authorization_id') == intake.AUTHORIZATION else 'owner-20261013-current-ticket-three-calls' if job.get('ticket_id') else 'owner-20261013-four-calls'))],
                    cwd=ROOT, stdout=log, stderr=log, timeout=260, check=False)
            if not (directory / 'outcome.json').exists():
                write_new(directory / 'outcome.json', {'status': 'failed', 'error_code': 'worker_terminated_no_retry', 'exit_code': result.returncode})
        except Exception:
            if not (directory / 'outcome.json').exists():
                write_new(directory / 'outcome.json', {'status': 'failed', 'error_code': 'worker_timeout_unknown_outcome'})
        finally:
            ACTIVE.discard(job['id'])
            (STORE / 'active.lock').rmdir()
    threading.Thread(target=run, daemon=True).start()
    return public(job)


@router.get('/config', dependencies=[Depends(guard)])
def config(ticket_id: int | None = None, draft_id: uuid.UUID | None = None, session: Session = Depends(get_session)):
    result = {'enabled': True, 'live_enabled': os.getenv('QUALITY_EVAL_DEMO_LIVE', '').lower() == 'true',
            'max_live_calls': 4, 'automatic_evaluation': False, 'policy_scope': 'approved_refund_subset',
            'prompt_version': selected_prompt()}
    result['case_live_enabled'] = result['live_enabled'] and not os.getenv('QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS', '').strip() and not intake.enabled()
    if ticket_id:
        try:
            ticket, draft, sources = ticket_snapshot(session, ticket_id, draft_id)
            if result['prompt_version'] == OMISSION_PROMPT and str(ticket_id) != os.getenv('QUALITY_EVAL_DEMO_OMISSION_TICKET_ID'):
                raise HTTPException(409, 'new_prompt_requires_single_authorized_ticket')
            if not result['live_enabled']: raise HTTPException(409, 'live_mode_disabled')
            result['ticket_eligibility'] = {'eligible': True, 'reason': None, 'draft_id': str(draft.id),
                'retrieval_run_id': str(draft.retrieval_run_id), 'draft_revision': str(draft.id),
                'original_customer_reply': draft.customer_reply, 'original_internal_hash': sha(draft.internal_reply),
                'generation_sources': sources, 'verified_fact_status': 'no_trusted_case_records_available',
                'controlled_intake': bool(intake.origin(ticket)),
                'max_live_calls': 4 if intake.origin(ticket) else 3}
        except HTTPException as exc:
            result['ticket_eligibility'] = {'eligible': False, 'reason': exc.detail}
    return result


@router.post('/evaluate', status_code=202, dependencies=[Depends(guard)])
def evaluate(body: EvaluationRequest, session: Session = Depends(get_session)):
    if body.mode == 'live' and os.getenv('QUALITY_EVAL_DEMO_LIVE', '').lower() != 'true':
        raise HTTPException(403, 'Live experiment not enabled')
    job = {'id': str(uuid.uuid4()), 'boot': BOOT, 'mode': body.mode, 'operation': 'evaluate',
           'case_id': body.case_id, 'as_of': datetime.now(timezone.utc).isoformat()}
    if body.mode == 'live':
        job['prompt_version'] = selected_prompt()
        if job['prompt_version'] == OMISSION_PROMPT:
            if body.case_id or str(body.ticket_id) != os.getenv('QUALITY_EVAL_DEMO_OMISSION_TICKET_ID'):
                raise HTTPException(409, 'new_prompt_requires_single_authorized_ticket')
            if body.evaluation_target_type != 'human_edit' or body.text != intake.MANUAL_TEST:
                raise HTTPException(409, 'new_prompt_requires_exact_manual_test_snapshot')
            job['authorization_id'] = OMISSION_AUTHORIZATION
    if body.case_id:
        if body.mode == 'live' and (os.getenv('QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS', '').strip() or intake.enabled()):
            raise HTTPException(403, 'current_ticket_authorization_does_not_cover_sandbox_live_calls')
        if body.ticket_id or body.draft_id or body.text: raise HTTPException(422, 'Fixed case cannot contain ticket data')
        if body.mode == 'replay' and body.case_id != 'C002': raise HTTPException(422, 'Replay only supports saved C002')
        # Same fixed inputs as frozen experiment, never Gold labels in model input.
        candidates = read(EXPERIMENT / 'GOLD_CANDIDATES_V1.1.json')['cases']
        case = next(c for c in candidates if c['review_id'] == 'EO-' + body.case_id)
        job['text'] = case['candidate_reply']
        job['question'] = case['customer_question']
        job['binding'] = body.case_id
    else:
        if body.mode != 'live' or not body.ticket_id or not body.draft_id or not body.text:
            raise HTTPException(422, 'Ticket evaluation requires a saved draft and exact text snapshot')
        ticket, draft, sources = ticket_snapshot(session, body.ticket_id, body.draft_id)
        controlled = intake.origin(ticket)
        if body.evaluation_target_type == 'manual_test' and (not controlled or body.text != intake.MANUAL_TEST):
            raise HTTPException(409, 'manual_test_requires_controlled_fixture_and_exact_text')
        if body.evaluation_target_type == 'manual_test':
            approved_original = False
            for path in STORE.glob('*/job.json'):
                previous = read(path)
                outcome = path.with_name('outcome.json')
                if (previous.get('ticket_id') == ticket.id and previous.get('draft_id') == str(draft.id)
                        and previous.get('evaluation_target_type') == 'ai_original' and outcome.exists()):
                    saved = read(outcome)
                    if saved.get('status') == 'completed' and saved['result']['initial']['decision'] == 'PASS': approved_original = True
            if not approved_original: raise HTTPException(409, 'manual_fault_injection_requires_original_pass')
        if body.evaluation_target_type == 'ai_original' and body.text != draft.customer_reply:
            raise HTTPException(409, 'original_customer_reply_snapshot_mismatch')
        job.update(ticket_id=ticket.id, draft_id=str(draft.id), retrieval_run_id=str(draft.retrieval_run_id),
                   draft_revision=str(draft.id), evaluation_target_type=body.evaluation_target_type,
                   original_internal_hash=sha(draft.internal_reply), original_customer_hash=sha(draft.customer_reply),
                   ticket_fingerprint=ticket_fingerprint(ticket),
                   authorization_id=job.get('authorization_id') or (intake.AUTHORIZATION if controlled else None),
                   text=body.text, question=ticket.description, binding=f'ticket-{ticket.id}', sources=sources)
    # Exact immutable snapshot dedup, including failures. No hidden retries.
    identity = {k: job.get(k) for k in ('mode', 'case_id', 'ticket_id', 'draft_id', 'text', 'operation')}
    if job.get('ticket_id'): identity['evaluation_target_type'] = job['evaluation_target_type']
    # Preserve historical default keys; the new prompt is a distinct experiment.
    if job.get('prompt_version', DEFAULT_PROMPT) != DEFAULT_PROMPT:
        identity.update(prompt_version=job['prompt_version'], authorization_id=job['authorization_id'])
    key = sha(json.dumps(identity, sort_keys=True))
    with LOCK:
        if STORE.exists():
            for path in STORE.glob('*/job.json'):
                previous = read(path)
                if previous.get('dedup_key') == key: return public(previous)
        job['dedup_key'] = key
        return launch(job)


@router.get('/runs/{identifier}', dependencies=[Depends(guard)])
def get_run(identifier: str, session: Session = Depends(get_session)):
    return public(get_job(identifier), session)


@router.get('/history', dependencies=[Depends(guard)])
def history(ticket_id: int | None = None, draft_id: uuid.UUID | None = None, case_id: Literal['C002', 'C008'] | None = None, session: Session = Depends(get_session)):
    jobs = [read(p) for p in STORE.glob('*/job.json')] if STORE.exists() else []
    return [public(j, session) for j in sorted(jobs, key=lambda j: j['as_of'])
            if (case_id and j.get('case_id') == case_id) or
               (not case_id and ticket_id and draft_id and j.get('ticket_id') == ticket_id and j.get('draft_id') == str(draft_id))]


@router.post('/runs/{identifier}/optimize', status_code=202, dependencies=[Depends(guard)])
def optimize(identifier: str, session: Session = Depends(get_session)):
    parent = get_job(identifier)
    if parent['mode'] == 'live' and parent.get('prompt_version', DEFAULT_PROMPT) != selected_prompt():
        raise HTTPException(409, 'optimization_prompt_version_mismatch')
    if parent.get('ticket_id'):
        ticket, draft, sources = ticket_snapshot(session, parent['ticket_id'], uuid.UUID(parent['draft_id']))
        if (ticket_fingerprint(ticket) != parent.get('ticket_fingerprint')
                or sha(draft.internal_reply) != parent.get('original_internal_hash') or sources != parent['sources']):
            raise HTTPException(409, 'optimization_snapshot_no_longer_current')
    outcome_path = STORE / parent['id'] / 'outcome.json'
    if not outcome_path.exists(): raise HTTPException(409, 'Evaluation not completed')
    outcome = read(outcome_path)
    if outcome['status'] != 'completed' or outcome['result']['initial']['decision'] != 'FIXABLE':
        raise HTTPException(409, 'Python Gate does not allow optimization')
    if parent['operation'] != 'evaluate': raise HTTPException(409, 'One optimization round only')
    if parent['mode'] == 'live' and os.getenv('QUALITY_EVAL_DEMO_LIVE', '').lower() != 'true':
        raise HTTPException(403, 'Live experiment not enabled')
    with LOCK:
        for path in STORE.glob('*/job.json'):
            child = read(path)
            if child.get('parent_id') == identifier: return public(child)
        job = {**parent, 'id': str(uuid.uuid4()), 'boot': BOOT, 'parent_id': identifier,
               'operation': 'optimize', 'as_of': datetime.now(timezone.utc).isoformat(),
               'dedup_key': None, 'parent_result': outcome['result']}
        return launch(job)
