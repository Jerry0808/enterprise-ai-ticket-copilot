"""New opt-in API isolation, ownership and durable dedup. No paid requests."""
import os
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import quality_demo_api as api
from support import BackendTestCase
from sqlmodel import Session
from document_rag_models import DocumentRagModel, DocumentRetrievalRun, DocumentRagDraft


class QualityDemoBridgeTests(BackendTestCase):
    def test_new_prompt_is_explicit_versioned_and_deduplicated_separately(self):
        owner, body = self.saved_refund_fixture()
        body.update(text=api.intake.MANUAL_TEST, evaluation_target_type='human_edit')
        jobs = []
        def capture(job):
            jobs.append(job.copy())
            return job
        with patch.object(api, 'launch', side_effect=capture):
            old = self.http.post('/quality-demo/evaluate', json=body)
            self.assertEqual(old.status_code, 202)
            with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_PROMPT_VERSION': api.OMISSION_PROMPT,
                                         'QUALITY_EVAL_DEMO_OMISSION_TICKET_ID': str(owner.id)}):
                new = self.http.post('/quality-demo/evaluate', json=body)
                self.assertEqual(new.status_code, 202, new.text)
                config = self.http.get(f'/quality-demo/config?ticket_id={owner.id}').json()
                self.assertEqual(config['prompt_version'], api.OMISSION_PROMPT)
                self.assertTrue(config['ticket_eligibility']['eligible'])
            self.assertEqual(jobs[0]['prompt_version'], api.DEFAULT_PROMPT)
            self.assertEqual(jobs[1]['prompt_version'], api.OMISSION_PROMPT)
            self.assertEqual(jobs[1]['authorization_id'], api.OMISSION_AUTHORIZATION)
            self.assertNotEqual(jobs[0]['dedup_key'], jobs[1]['dedup_key'])
            self.assertEqual(api.public(jobs[1])['version'], api.OMISSION_PROMPT)

    def test_new_prompt_rejects_wrong_ticket_text_or_unknown_version_before_launch(self):
        owner, body = self.saved_refund_fixture()
        with patch.object(api, 'launch') as launch, patch.dict(os.environ, {
                'QUALITY_EVAL_DEMO_PROMPT_VERSION': api.OMISSION_PROMPT,
                'QUALITY_EVAL_DEMO_OMISSION_TICKET_ID': str(owner.id)}):
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            body.update(text=api.intake.MANUAL_TEST, evaluation_target_type='human_edit')
            body['ticket_id'] = owner.id + 999
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_PROMPT_VERSION': 'unknown'}):
                self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            launch.assert_not_called()

    def setUp(self):
        super().setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.store = patch.object(api, 'STORE', Path(self.temp.name))
        self.store.start()
        self.authorization = patch.object(api, 'AUTHORIZATIONS', Path(self.temp.name) / 'authorizations.json')
        self.authorization.start()
        self.env = patch.dict(os.environ, {'ENABLE_QUALITY_EVAL_DEMO': 'true', 'APP_ENV': 'local', 'QUALITY_EVAL_DEMO_LIVE': 'false', 'QUALITY_EVAL_DEMO_CONTROLLED_INTAKE': 'false'})
        self.env.start()
        self.app = FastAPI()
        self.app.include_router(api.router)
        self.app.dependency_overrides[api.get_session] = lambda: None
        self.http = TestClient(self.app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))

    def tearDown(self):
        self.env.stop(); self.authorization.stop(); self.store.stop(); self.temp.cleanup()
        super().tearDown()

    def test_flag_off_rejects_all_operations(self):
        with patch.dict(os.environ, {'ENABLE_QUALITY_EVAL_DEMO': 'false'}), patch.object(api, 'launch') as launch:
            self.assertEqual(self.http.get('/quality-demo/config').status_code, 404)
            self.assertEqual(self.http.post('/quality-demo/evaluate', json={'case_id': 'C002'}).status_code, 404)
            launch.assert_not_called()

    def saved_refund_fixture(self, approved=True):
        from document_rag_models import KnowledgeDocument, KnowledgeChunk, TicketKnowledgeChunk
        DocumentRagModel.metadata.create_all(self.engine)
        owner = self.create_ticket(description='退款核准後多久可以收到？')
        chunks = api.read(api.ROOT / 'output/pdf/novashop-canonical-v2.0.0-accepted/chunking-v2/chunks.json')['chunks']
        chunk = next(c for c in chunks if 'NS-R020' in c['rule_ids'])
        with Session(self.engine) as session:
            document = KnowledgeDocument(company='NovaShop', document_key=chunk['document_key'],
                title=chunk['document_title'], document_type='policy', filename='synthetic.pdf',
                version='2.0.0', file_hash=chunk['pdf_hash'])
            session.add(document); session.flush()
            stored = KnowledgeChunk(document_id=document.id, chunk_index=0, page_start=chunk['page_start'],
                page_end=chunk['page_end'], section_title='Fixture', content=chunk['content'],
                content_hash=chunk['content_sha256'], applicability='core', scope_note='', source_chunk_key=chunk['chunk_id'])
            run = DocumentRetrievalRun(ticket_id=owner.id)
            session.add(stored); session.add(run); session.flush()
            session.add(TicketKnowledgeChunk(retrieval_run_id=run.id, chunk_id=stored.id, rank=1, similarity=.9, source_label='S1'))
            draft = DocumentRagDraft(ticket_id=owner.id, retrieval_run_id=run.id, model='gemini-saved',
                prompt_version='saved', customer_reply='退款通常需要5至10個工作天。', internal_reply='退款通常需要5至10個工作天。[S1]')
            session.add(draft); session.commit(); session.refresh(draft)
            approval = {'is_synthetic': True, 'owner_confirmed': approved, 'policy_scope': 'approved_refund_subset',
                'ticket_fingerprint': api.ticket_fingerprint(owner), 'draft_id': str(draft.id),
                'retrieval_run_id': str(run.id), 'internal_hash': api.sha(draft.internal_reply),
                'customer_hash': api.sha(draft.customer_reply)}
            api.write_new(api.AUTHORIZATIONS, {str(owner.id): approval})
            body = {'mode': 'live', 'ticket_id': owner.id, 'draft_id': str(draft.id),
                    'text': draft.customer_reply, 'evaluation_target_type': 'ai_original'}
        def dependency():
            with Session(self.engine) as session: yield session
        self.app.dependency_overrides[api.get_session] = dependency
        os.environ['QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS'] = str(owner.id)
        os.environ['QUALITY_EVAL_DEMO_LIVE'] = 'true'
        return owner, body

    def test_allowlist_without_snapshot_attestation_does_not_authorize(self):
        owner, body = self.saved_refund_fixture(approved=False)
        with patch.object(api, 'launch') as launch:
            config = self.http.get(f'/quality-demo/config?ticket_id={owner.id}&draft_id={body["draft_id"]}').json()
            self.assertFalse(config['ticket_eligibility']['eligible'])
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            launch.assert_not_called()

    def test_customer_facing_no_labels_still_loads_saved_generation_sources(self):
        owner, body = self.saved_refund_fixture()
        with patch.object(api, 'launch', side_effect=lambda job: job):
            response = self.http.post('/quality-demo/evaluate', json=body)
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(response.json()['sources'][0]['source_label'], 'S1')
            self.assertNotIn('[S1]', response.json()['text'])
            self.assertEqual(response.json()['evaluation_target_type'], 'ai_original')
        self.assertTrue(self.http.get(f'/quality-demo/config?ticket_id={owner.id}').json()['ticket_eligibility']['eligible'])

    def test_original_and_human_snapshot_cannot_be_confused(self):
        _, body = self.saved_refund_fixture()
        body['text'] = '人工修改稿'
        with patch.object(api, 'launch', side_effect=lambda job: job) as launch:
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            launch.assert_not_called()
            body['evaluation_target_type'] = 'human_edit'
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 202)

    def test_stale_draft_is_rejected_even_when_owned(self):
        owner, body = self.saved_refund_fixture()
        from datetime import datetime, timezone, timedelta
        with Session(self.engine) as session:
            old = session.get(DocumentRagDraft, uuid.UUID(body['draft_id']))
            session.add(DocumentRagDraft(ticket_id=owner.id, retrieval_run_id=old.retrieval_run_id,
                internal_reply=old.internal_reply, customer_reply=old.customer_reply, model='gemini-saved',
                prompt_version='saved', generated_at=datetime.now(timezone.utc) + timedelta(seconds=1)))
            session.commit()
        with patch.object(api, 'launch') as launch:
            response = self.http.post('/quality-demo/evaluate', json=body)
            self.assertEqual(response.json()['detail'], 'draft_is_not_current')
            launch.assert_not_called()

    def test_corrupted_source_content_is_not_repaired(self):
        owner, body = self.saved_refund_fixture()
        from document_rag_models import KnowledgeChunk
        from sqlmodel import select
        with Session(self.engine) as session:
            source = session.exec(select(KnowledgeChunk)).first()
            source.content += 'tampered'
            session.add(source); session.commit()
        with patch.object(api, 'launch') as launch:
            response = self.http.post('/quality-demo/evaluate', json=body)
            self.assertEqual(response.json()['detail'], 'original_rag_source_incompatible_with_frozen_policy')
            launch.assert_not_called()

    def test_controlled_intake_exact_fixture_only_and_claim_once(self):
        from support_api import SupportRequest
        from starlette.requests import Request
        request = Request({'type': 'http', 'method': 'POST', 'scheme': 'http', 'path': '/support/tickets',
            'server': ('127.0.0.1', 18280), 'client': ('127.0.0.1', 1234), 'headers': []})
        payload = SupportRequest(customer_name='合成退款展示客戶', customer_email='quality.demo@example.com',
            subject='合成退款新工單驗收 / 1', description=api.intake.QUESTION)
        with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_CONTROLLED_INTAKE': 'true', 'QUALITY_EVAL_DEMO_LIVE': 'true'}), patch.object(api.intake, 'STORE', Path(self.temp.name)):
            wrong = payload.model_copy(update={'description': 'Real unrelated customer question'})
            with self.assertRaises(api.HTTPException): api.intake.prepare(wrong, request)
            self.assertEqual(api.intake.prepare(payload, request), 1)
            with self.assertRaises(api.HTTPException): api.intake.prepare(payload, request)

    def test_controlled_origin_grants_only_first_real_generation_not_arbitrary_id(self):
        from models import Ticket
        owner, body = self.saved_refund_fixture(approved=False)
        with Session(self.engine) as session:
            ticket = session.get(Ticket, owner.id)
            ticket.customer_name = '合成退款展示客戶'; ticket.customer_email = 'quality.demo@example.com'
            ticket.subject = '合成退款新工單驗收 / 1'; ticket.description = api.intake.QUESTION
            ticket.ai_suggested_reply = session.get(DocumentRagDraft, uuid.UUID(body['draft_id'])).customer_reply
            session.add(ticket); session.commit(); session.refresh(ticket)
            with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_CONTROLLED_INTAKE': 'true', 'QUALITY_EVAL_DEMO_LIVE': 'true', 'QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS': ''}), patch.object(api.intake, 'STORE', Path(self.temp.name)):
                self.assertFalse(self.http.get(f'/quality-demo/config?ticket_id={ticket.id}').json()['ticket_eligibility']['eligible'])
                api.write_new(api.intake.STORE / '01.intake-intent.json', {'slot': 1, 'authorization': api.intake.AUTHORIZATION,
                    'question_hash': api.sha(api.intake.QUESTION)})
                api.intake.complete(1, ticket)
                self.assertTrue(self.http.get(f'/quality-demo/config?ticket_id={ticket.id}').json()['ticket_eligibility']['eligible'])
                with patch.object(api, 'launch', side_effect=lambda job: job):
                    result = self.http.post('/quality-demo/evaluate', json=body)
                    self.assertEqual(result.status_code, 202, result.text)
                    self.assertEqual(result.json()['authorization_id'], api.intake.AUTHORIZATION)
                changed = api.read(api.intake.STORE / '01.draft-binding.json')
                changed['draft_id'] = 'not-current'
                (api.intake.STORE / '01.draft-binding.json').write_text(__import__('json').dumps(changed))
                self.assertFalse(self.http.get(f'/quality-demo/config?ticket_id={ticket.id}').json()['ticket_eligibility']['eligible'])

    def test_manual_test_snapshot_cannot_bypass_original_pass(self):
        _, body = self.saved_refund_fixture()
        body.update(evaluation_target_type='manual_test', text=api.intake.MANUAL_TEST)
        with patch.object(api, 'launch') as launch:
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            launch.assert_not_called()

    def test_local_only_cloud_denied(self):
        with patch.dict(os.environ, {'APP_ENV': 'cloud_demo'}):
            self.assertEqual(self.http.get('/quality-demo/config').status_code, 403)

    def test_proxy_headers_and_remote_peers_rejected(self):
        self.assertEqual(self.http.get('/quality-demo/config', headers={'X-Forwarded-For': '127.0.0.1'}).status_code, 403)
        remote = TestClient(self.app, base_url='http://localhost', client=('192.0.2.10', 50000))
        self.assertEqual(remote.get('/quality-demo/config').status_code, 403)

    def test_live_flag_required_and_foreign_origin_rejected(self):
        self.assertEqual(self.http.post('/quality-demo/evaluate', json={'mode': 'live', 'case_id': 'C002'}).status_code, 403)
        self.assertEqual(self.http.post('/quality-demo/evaluate', headers={'Origin': 'https://evil.invalid'}, json={'case_id': 'C002'}).status_code, 403)

    def test_current_ticket_authorization_cannot_charge_sandbox_calls(self):
        with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_LIVE': 'true', 'QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS': '41'}), patch.object(api, 'launch') as launch:
            self.assertFalse(self.http.get('/quality-demo/config').json()['case_live_enabled'])
            self.assertEqual(self.http.post('/quality-demo/evaluate', json={'mode': 'live', 'case_id': 'C002'}).status_code, 403)
            launch.assert_not_called()

    def test_fixed_case_rejects_frontend_text_and_fake_facts(self):
        for extra in ({'text': 'replacement'}, {'verified_facts': []}, {'policies': []}):
            self.assertEqual(self.http.post('/quality-demo/evaluate', json={'case_id': 'C002', **extra}).status_code, 422)

    def test_replay_does_not_allow_c008_or_ticket(self):
        self.assertEqual(self.http.post('/quality-demo/evaluate', json={'case_id': 'C008'}).status_code, 422)
        self.assertEqual(self.http.post('/quality-demo/evaluate', json={'ticket_id': 1}).status_code, 422)

    def test_id_path_traversal_rejected(self):
        with self.assertRaises(api.HTTPException): api.get_job('../job')

    def test_dedup_preserves_failure_and_does_not_retry(self):
        identifier = str(uuid.uuid4())
        def launch(job):
            job['id'] = identifier
            folder = api.STORE / identifier
            folder.mkdir()
            api.write_new(folder / 'job.json', job)
            api.write_new(folder / 'outcome.json', {'status': 'failed', 'error_code': 'contract_failed'})
            return api.public(job)
        with patch.object(api, 'launch', side_effect=launch) as start:
            a = self.http.post('/quality-demo/evaluate', json={'case_id': 'C002'})
            b = self.http.post('/quality-demo/evaluate', json={'case_id': 'C002'})
            self.assertEqual(a.json(), b.json())
            self.assertEqual(start.call_count, 1)
            self.assertEqual(b.json()['status'], 'failed')
            self.assertNotIn('result', b.json())

    def test_unknown_restarted_operation_is_failure_not_pass(self):
        folder = api.STORE / str(uuid.uuid4()); folder.mkdir()
        job = {'id': folder.name, 'mode': 'live', 'operation': 'evaluate', 'text': 'test', 'as_of': '2026-10-13', 'boot': 'old'}
        self.assertEqual(api.public(job)['status'], 'failed')

    def test_review_cannot_optimize(self):
        identifier = str(uuid.uuid4()); folder = api.STORE / identifier; folder.mkdir()
        job = {'id': identifier, 'mode': 'replay', 'operation': 'evaluate'}
        api.write_new(folder / 'job.json', job)
        api.write_new(folder / 'outcome.json', {'status': 'completed', 'result': {'initial': {'decision': 'REVIEW'}}})
        with patch.object(api, 'launch') as launch:
            self.assertEqual(self.http.post(f'/quality-demo/runs/{identifier}/optimize').status_code, 409)
            launch.assert_not_called()

    def test_missing_saved_draft_and_cross_ticket_cannot_launch(self):
        with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_LIVE': 'true'}), patch.object(api, 'launch') as launch:
            self.assertEqual(self.http.post('/quality-demo/evaluate', json={'mode': 'live', 'text': 'test'}).status_code, 422)
            launch.assert_not_called()

    def test_actual_saved_draft_ownership_and_synthetic_allowlist(self):
        DocumentRagModel.metadata.create_all(self.engine)
        owner = self.create_ticket()
        other = self.create_ticket()
        with Session(self.engine) as session:
            retrieval = DocumentRetrievalRun(ticket_id=owner.id, retrieval_config={}, corpus_fingerprint='a'*64, query_input_hash='b'*64)
            session.add(retrieval); session.commit()
            draft = DocumentRagDraft(ticket_id=owner.id, retrieval_run_id=retrieval.id,
                internal_reply='Test', customer_reply='Test', model='saved-model', prompt_version='saved-version')
            session.add(draft); session.commit()
            draft_id = str(draft.id)
        def session_dep():
            with Session(self.engine) as session: yield session
        self.app.dependency_overrides[api.get_session] = session_dep
        with patch.dict(os.environ, {'QUALITY_EVAL_DEMO_LIVE': 'true', 'QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS': ''}), patch.object(api, 'launch') as launch:
            body = {'mode': 'live', 'ticket_id': other.id, 'draft_id': draft_id, 'text': 'Snapshot'}
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 404)
            body['ticket_id'] = owner.id
            self.assertEqual(self.http.post('/quality-demo/evaluate', json=body).status_code, 409)
            launch.assert_not_called()
