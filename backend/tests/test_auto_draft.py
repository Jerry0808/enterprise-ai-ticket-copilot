"""Offline only: fake workflow, real temporary SQLite, never a model SDK."""
import os
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import event
from sqlmodel import Session

from support import BackendTestCase
from document_rag_models import (DocumentRagModel, KnowledgeDocument, KnowledgeChunk,
    DocumentRetrievalRun, DocumentRagDraft, TicketKnowledgeChunk)
from models import Ticket
from services import draft_task_service as tasks
from services.document_workflow_service import document_context, document_contexts
import support_api


class AutoDraftTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        self.env = patch.dict(os.environ, {"RAG_MODE": "document", "APP_ENV": "local",
            "AUTO_DRAFT_ON_CREATE": "true", "SUPPORT_FORM_ENABLED": "true",
            "SUPPORT_FORM_CODE": "synthetic-support-code-only"})
        self.env.start()
        self.addCleanup(self.env.stop)
        support_api._submissions.clear()

    def test_support_commits_before_auto_ai_and_failure_does_not_break_receipt(self):
        def fail(**kwargs):
            with Session(self.engine) as session:
                saved = session.get(Ticket, kwargs['ticket_id'])
                self.assertEqual(saved.subject, '合成問題')
            return SimpleNamespace(reply=SimpleNamespace(status='failed'))
        with patch('services.document_workflow_service.run_document_workflow', side_effect=fail) as ai:
            response = self.client.post('/support/tickets', headers={'X-Support-Code':'synthetic-support-code-only'},
                json=dict(customer_name='測試', customer_email='demo@example.com', subject='合成問題', description='一般政策詢問'))
        self.assertEqual(response.status_code, 201)
        ai.assert_called_once()
        ticket_id = int(response.json()['ticket_number'].split('-')[1])
        loaded = self.client.get(f'/tickets/{ticket_id}').json()
        self.assertEqual(loaded['ai_draft_status'], 'failed')
        self.assertEqual(loaded['status'], 'open')
        self.assertEqual(loaded['final_response'], '')

    def test_agent_create_queues_once_and_success_is_persisted_before_ready(self):
        def save(**kwargs):
            with Session(self.engine) as session:
                ticket = session.get(Ticket, kwargs['ticket_id'])
                ticket.ai_suggested_reply = '合成模型草稿'
                session.add(ticket)
                session.commit()
            return SimpleNamespace(reply=SimpleNamespace(status='succeeded'))
        with patch('services.document_workflow_service.run_document_workflow', side_effect=save) as ai:
            response = self.client.post('/tickets', json={'subject':'合成', 'description':'問題', 'channel':'web form'})
            ticket_id = response.json()['id']
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()['ai_draft_status'], 'pending')
            self.assertEqual(self.client.post(f'/tickets/{ticket_id}/ai-workflow').status_code, 409)
            ai.assert_called_once()
        loaded = self.client.get(f'/tickets/{ticket_id}').json()
        self.assertEqual(loaded['ai_draft_status'], 'ready')
        self.assertEqual(loaded['status'], 'open')
        self.assertEqual(loaded['final_response'], '')

    def test_pending_duplicate_and_concurrent_retry_rejected(self):
        ticket = self.create_ticket()
        bg = BackgroundTasks()
        tasks.enqueue(bg, self.engine, ticket.id)
        tasks.enqueue(bg, self.engine, ticket.id)
        self.assertEqual(len(bg.tasks), 1)
        with self.assertRaises(HTTPException):
            tasks.retry(self.engine, ticket.id)
        tasks._states[self.engine][ticket.id] = 'failed'
        entered, release = Event(), Event()
        def fake(**kwargs):
            entered.set()
            release.wait(5)
            return SimpleNamespace(reply=SimpleNamespace(status='failed'))
        with patch('services.document_workflow_service.run_document_workflow', side_effect=fake) as ai:
            worker = Thread(target=tasks.retry, args=(self.engine, ticket.id))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(tasks.status(self.engine, ticket), 'running')
                with self.assertRaises(HTTPException):
                    tasks.retry(self.engine, ticket.id)
            finally:
                release.set()
                worker.join(5)
            ai.assert_called_once()

    def test_unknown_after_restart_is_not_automatically_retried(self):
        ticket = self.create_ticket()
        self.assertEqual(tasks.status(self.engine, ticket), 'unknown')
        with patch('services.document_workflow_service.run_document_workflow') as ai:
            self.assertEqual(self.client.post(f'/tickets/{ticket.id}/ai-workflow').status_code, 409)
            self.client.get(f'/tickets/{ticket.id}')
            self.client.get('/tickets')
            ai.assert_not_called()

    def test_unexpected_failure_is_unknown_and_preserves_ticket(self):
        ticket = self.create_ticket()
        tasks.enqueue(BackgroundTasks(), self.engine, ticket.id)
        with patch('services.document_workflow_service.run_document_workflow', side_effect=RuntimeError('sensitive')):
            tasks._execute(self.engine, ticket.id)
        self.assertEqual(tasks.status(self.engine, ticket), 'unknown')
        self.assertEqual(self.get_ticket(ticket.id).status, 'open')

    def test_closed_ticket_never_calls_provider(self):
        ticket = self.create_ticket(status='resolved')
        tasks.enqueue(BackgroundTasks(), self.engine, ticket.id)
        with patch('services.document_workflow_service.run_document_workflow') as ai:
            tasks._execute(self.engine, ticket.id)
            ai.assert_not_called()

    def test_opt_in_is_local_document_only(self):
        for values in ({'AUTO_DRAFT_ON_CREATE':'false'}, {'RAG_MODE':'legacy'}, {'APP_ENV':'cloud_demo'}):
            with self.subTest(values=values), patch.dict(os.environ, values):
                bg = BackgroundTasks()
                tasks.enqueue(bg, self.engine, 1)
                self.assertEqual(bg.tasks, [])

    def test_dispatch_error_keeps_ticket_and_allows_explicit_retry(self):
        ticket = self.create_ticket()
        with patch.object(BackgroundTasks, 'add_task', side_effect=RuntimeError('synthetic')):
            tasks.enqueue(BackgroundTasks(), self.engine, ticket.id)
        self.assertEqual(tasks.status(self.engine, ticket), 'failed')
        self.assertIsNotNone(self.get_ticket(ticket.id))

    def test_bulk_context_matches_original_without_n_plus_one_or_vectors(self):
        first = self.create_ticket()
        second = self.create_ticket()
        with Session(self.engine) as session:
            doc = KnowledgeDocument(company='Synthetic', document_key='test', title='合成政策',
                document_type='policy', filename='synthetic.pdf', version='1', file_hash='a'*64)
            session.add(doc); session.commit()
            chunk = KnowledgeChunk(document_id=doc.id, chunk_index=0, page_start=1, page_end=1,
                section_title='合成', content='合成知識', content_hash='b'*64, applicability='core', scope_note='test')
            run = DocumentRetrievalRun(ticket_id=first.id)
            session.add_all([chunk, run]); session.commit()
            session.add(TicketKnowledgeChunk(retrieval_run_id=run.id, chunk_id=chunk.id, rank=1, similarity=.8, source_label='S1'))
            session.add(DocumentRagDraft(ticket_id=first.id, retrieval_run_id=run.id, internal_reply='合成[S1]',
                customer_reply='合成', model='fake', prompt_version='fake'))
            session.commit()
            expected = {t.id: document_context(session, t.id) for t in [first, second]}
            statements = []
            def capture(conn, cursor, statement, parameters, context, executemany):
                statements.append(statement)
            event.listen(self.engine, 'before_cursor_execute', capture)
            try:
                actual = document_contexts(session, [first.id, second.id])
            finally:
                event.remove(self.engine, 'before_cursor_execute', capture)
            self.assertEqual(actual, expected)
            self.assertEqual(len(statements), 3)
            self.assertNotIn('knowledge_chunk.embedding', statements[-1])
