import base64
import os
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from models import Ticket
from document_rag_models import DocumentRagModel, KnowledgeDocument, KnowledgeChunk, DocumentRagDraft
from quality_models import QualityModel, QualityEvaluation
from services.document_reply_service import DraftRepresentations, generate_and_save_document_draft
from services.document_retrieval_service import RetrievedChunk
from services.ticket_creation_service import persist_ticket
from support import BackendTestCase
import support_api


class SupportApiTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)
        self.settings = patch.dict(os.environ, {"SUPPORT_FORM_ENABLED":"true",
            "SUPPORT_FORM_CODE":"synthetic-support-code-only", "APP_ENV":"local"})
        self.settings.start()
        self.addCleanup(self.settings.stop)
        support_api._submissions.clear()
        self.headers = {"X-Support-Code":"synthetic-support-code-only"}
        self.payload = dict(customer_name="展示客戶", customer_email="demo.customer@example.com",
            subject="合成網站問題", description="請問退款核准後需要多久？")

    def post(self, payload=None, headers=None):
        return self.client.post('/support/tickets', json=self.payload if payload is None else payload,
                                headers=self.headers if headers is None else headers)

    def test_real_persistence_reopens_in_agent_list_without_ai_or_email(self):
        with patch('support_api.persist_ticket', wraps=persist_ticket) as shared, \
             patch('main.execute_ai_workflow') as ai, \
             patch('main.create_email_outbound_provider_from_environment') as smtp:
            response = self.post()
            self.assertEqual(response.status_code, 201)
            receipt = response.json()
            self.assertEqual(set(receipt), {'ticket_number', 'subject'})
            self.assertEqual(receipt['subject'], self.payload['subject'])
            ticket_id = int(receipt['ticket_number'].split('-')[1])
            shared.assert_called_once()
            ai.assert_not_called()
            smtp.assert_not_called()
        with Session(self.engine) as session:
            ticket = session.get(Ticket, ticket_id)
            self.assertEqual(ticket.channel, 'web form')
            self.assertEqual(ticket.subject, self.payload['subject'])
            self.assertEqual(ticket.status, 'open')
            self.assertEqual(ticket.ai_suggested_reply, '')
        # New request / new DB session, not a frontend success placeholder.
        loaded = self.client.get('/tickets').json()
        self.assertTrue(any(t['id'] == ticket_id and t['description'] == self.payload['description'] for t in loaded))

    def test_blank_invalid_email_and_overlong_fields_rejected(self):
        for key, value in [('customer_name',' '), ('description',' '), ('subject',''),
                           ('customer_email','not-an-email'), ('subject','a'*161),
                           ('customer_name','a'*81), ('description','a'*5001),
                           ('customer_email','a'*255)]:
            support_api._submissions.clear()
            with self.subTest(key=key):
                self.assertEqual(self.post({**self.payload, key:value}).status_code, 422)
        self.assertEqual(self.count_tickets(), 0)

    def test_client_cannot_inject_status_category_ai_or_channel(self):
        for key in ('status','category','channel','ai_suggested_reply','final_response'):
            support_api._submissions.clear()
            self.assertEqual(self.post({**self.payload,key:'injected'}).status_code, 422)
        self.assertEqual(self.count_tickets(), 0)

    def test_disabled_missing_short_or_shared_admin_code_fails_closed(self):
        for settings in ({'SUPPORT_FORM_ENABLED':'false'}, {'SUPPORT_FORM_CODE':''},
                         {'SUPPORT_FORM_CODE':'short'},
                         {'DEMO_ACCESS_PASSWORD':'synthetic-support-code-only'}):
            with patch.dict(os.environ, settings):
                self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.post(headers={}).status_code, 401)
        self.assertEqual(self.count_tickets(), 0)

    def test_support_credential_grants_no_agent_access_in_cloud_demo(self):
        with patch.dict(os.environ, {'APP_ENV':'cloud_demo', 'DEMO_ACCESS_USERNAME':'agent',
                'DEMO_ACCESS_PASSWORD':'synthetic-agent-password-only'}):
            self.assertEqual(self.post().status_code, 201)
            for path in ('/tickets','/quality/summary','/docs','/openapi.json','/support/tickets'):
                self.assertEqual(self.client.get(path,headers=self.headers).status_code, 401)
            for path in ('/tickets','/tickets/1/ai-workflow','/tickets/1/demo-send'):
                self.assertEqual(self.client.post(path,headers=self.headers,json={}).status_code,401)
            agent = 'Basic '+base64.b64encode(b'agent:synthetic-agent-password-only').decode()
            self.assertEqual(self.post(headers={'Authorization':agent}).status_code,401)
            self.assertEqual(len(self.client.get('/tickets', headers={'Authorization':agent}).json()),1)

    def test_bounded_submission_rate(self):
        for _ in range(5):
            self.assertEqual(self.post().status_code,201)
        self.assertEqual(self.post().status_code,429)
        self.assertEqual(self.count_tickets(),5)

    def test_local_demo_gate_protects_agent_data_without_cloud_deployment(self):
        with patch.dict(os.environ, {'DEMO_ACCESS_ENABLED':'true', 'DEMO_ACCESS_USERNAME':'agent',
                                    'DEMO_ACCESS_PASSWORD':'synthetic-agent-password-only'}):
            self.assertEqual(self.post().status_code,201)
            self.assertEqual(self.client.get('/tickets', headers=self.headers).status_code,401)
            self.assertEqual(self.client.get('/quality/summary', headers=self.headers).status_code,401)

    def test_support_to_real_workflow_persistence_with_fake_models_quality_disabled(self):
        ticket_id = int(self.post().json()['ticket_number'].split('-')[1])
        with Session(self.engine) as session:
            document = KnowledgeDocument(company='Synthetic', document_key='support_test', title='合成退款政策',
                document_type='policy', filename='synthetic.pdf', version='test', file_hash='a'*64)
            session.add(document); session.commit()
            chunk = KnowledgeChunk(document_id=document.id, chunk_index=0, page_start=1, page_end=1,
                section_title='合成時程', content='核准後通常5至10個工作天。', content_hash='b'*64,
                applicability='core', scope_note='synthetic test only')
            session.add(chunk); session.commit()
            source = RetrievedChunk(str(chunk.id),str(document.id),document.title,document.version,
                chunk.section_title,1,1,'policy',.9,'S1',chunk.content)
        def save(**kwargs):
            return generate_and_save_document_draft(**kwargs, generate=lambda *_: DraftRepresentations(
                '核准後通常5至10個工作天。[S1]', '核准後通常5至10個工作天。'))
        with patch.dict(os.environ, {'RAG_MODE':'document', 'QUALITY_EVALUATION_ENABLED':'false'}), \
             patch('services.document_workflow_service.retrieve_document_chunks', return_value=SimpleNamespace(
                results=[source],corpus_fingerprint='a'*64,query_input_hash='b'*64)), \
             patch('services.document_workflow_service.generate_and_save_document_draft',side_effect=save), \
             patch('services.quality_task_service.enqueue_evaluation') as enqueue:
            response = self.client.post(f'/tickets/{ticket_id}/ai-workflow')
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['reply']['status'],'succeeded')
            enqueue.assert_not_called()
            stored = next(t for t in self.client.get('/tickets').json() if t['id']==ticket_id)
            self.assertEqual(stored['status'],'open')
            self.assertTrue(stored['document_context']['generation_id'])
            self.assertEqual(stored['document_context']['sources'][0]['source_label'],'S1')
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(DocumentRagDraft)).all()),1)
            self.assertEqual(len(session.exec(select(QualityEvaluation)).all()),0)

    def test_database_failure_does_not_leak_error_or_claim_success(self):
        with patch('support_api.persist_ticket',side_effect=OperationalError('private SQL',{},Exception('private password'))):
            response = self.post()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.text)
        self.assertNotIn('ticket_number',response.json())
        self.assertEqual(self.count_tickets(),0)

    def test_manual_completion_still_works_without_ai(self):
        receipt = self.post().json()['ticket_number']
        ticket_id = int(receipt.split('-')[1])
        with patch.dict(os.environ, {'EMAIL_MODE':'demo'}), \
             patch('main.create_email_outbound_provider_from_environment') as smtp:
            response = self.client.post(f'/tickets/{ticket_id}/demo-send',
                json={'final_response':'人工核對後的合成回覆','response_origin':'manual'})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['status'],'resolved')
            self.assertTrue(response.json()['demo_submission'])
            self.assertFalse(response.json()['email_delivery_submitted'])
            smtp.assert_not_called()
