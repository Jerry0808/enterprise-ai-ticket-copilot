import asyncio
import json
import os
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from sqlmodel import Session, create_engine

import main
from document_rag_models import DocumentRagModel, KnowledgeDocument, KnowledgeChunk
from services.document_reply_service import DraftRepresentations, generate_and_save_document_draft
from services.document_retrieval_service import RetrievedChunk
from models import Ticket
from services.document_workflow_service import run_document_workflow
from services.ticket_ai_workflow_service import ResolvedTicketAiConflict


class DocumentWorkflowTests(unittest.TestCase):
    def test_no_insights_workflow_persists_evidence_and_draft_using_fake_generation(self):
        with Session(self.engine) as session:
            doc = KnowledgeDocument(company='NovaShop', document_key='refund', title='退款政策',
                document_type='policy', filename='refund.pdf', version='test', file_hash='a' * 64)
            session.add(doc)
            session.commit()
            chunk = KnowledgeChunk(document_id=doc.id, chunk_index=0, page_start=1, page_end=1,
                section_title='退款時程', content='核准後通常 5–10 個工作天。', content_hash='b' * 64,
                applicability='core', scope_note='synthetic')
            session.add(chunk)
            session.commit()
            source = RetrievedChunk(str(chunk.id), str(doc.id), doc.title, doc.version,
                chunk.section_title, 1, 1, 'policy', .9, 'S1', chunk.content)
        def fake_generate(ticket, sources):
            self.assertEqual(ticket.ai_summary, '')
            self.assertEqual(sources[0].chunk_id, source.chunk_id)
            return DraftRepresentations('核准後通常 5–10 個工作天。[S1]', '核准後通常 5–10 個工作天。')
        def save(**kwargs):
            return generate_and_save_document_draft(**kwargs, generate=fake_generate)
        with patch('services.document_workflow_service.document_analysis') as analysis, \
             patch('services.document_workflow_service.retrieve_document_chunks',
                   return_value=SimpleNamespace(results=[source], corpus_fingerprint='a' * 64, query_input_hash='b' * 64)), \
             patch('services.document_workflow_service.generate_and_save_document_draft', side_effect=save):
            result = run_document_workflow(engine=self.engine, ticket_id=self.ticket_id)
        analysis.assert_not_called()
        self.assertEqual(result.reply.status, 'succeeded')
        with Session(self.engine) as session:
            self.assertEqual(session.get(Ticket, self.ticket_id).ai_suggested_reply, '核准後通常 5–10 個工作天。')

    def test_default_workflow_skips_analysis_and_completes_without_insights(self):
        run_id = 'fake-persisted-run'
        with patch('services.document_workflow_service.document_analysis') as analysis, \
             patch('services.document_workflow_service.retrieve_document_chunks',
                   return_value=SimpleNamespace(results=[], corpus_fingerprint='fake', query_input_hash='fake')) as retrieve, \
             patch('services.document_workflow_service.persist_retrieval', return_value=run_id) as persist, \
             patch('services.document_workflow_service.generate_and_save_document_draft') as generate, \
             self.assertLogs('ticket_copilot.operations', level='INFO') as captured:
            result = run_document_workflow(engine=self.engine, ticket_id=self.ticket_id)
        analysis.assert_not_called()
        retrieve.assert_called_once()
        self.assertEqual(retrieve.call_args.kwargs['ticket'].ai_summary, '')
        persist.assert_called_once()
        generate.assert_called_once_with(engine=self.engine, ticket_id=self.ticket_id, run_id=run_id)
        self.assertEqual(result.analysis.status, 'skipped')
        self.assertEqual(result.retrieval.status, 'succeeded')
        self.assertEqual(result.reply.status, 'succeeded')
        logs = [json.loads(record.getMessage()) for record in captured.records]
        self.assertEqual(logs[-1]['status'], 'completed')
        self.assertEqual(logs[-1]['analysis_status'], 'skipped')
        with Session(self.engine) as session:
            self.assertEqual(session.get(Ticket, self.ticket_id).ai_summary, '')

    def test_document_api_dispatch_does_not_supply_analysis_provider(self):
        with patch.dict(os.environ, {'RAG_MODE': 'document'}), \
             patch.object(main, 'run_document_workflow') as workflow, \
             patch.object(main, 'analyze_ticket') as analysis:
            with Session(self.engine) as session:
                main.execute_ai_workflow(session, self.ticket_id)
        workflow.assert_called_once_with(engine=self.engine, ticket_id=self.ticket_id)
        analysis.assert_not_called()

    def setUp(self):
        self.engine = create_engine('sqlite://')
        Ticket.__table__.create(self.engine)
        DocumentRagModel.metadata.create_all(self.engine)
        with Session(self.engine) as session:
            ticket = Ticket(subject='合成問題', description='退款', channel='web form')
            session.add(ticket)
            session.commit()
            self.ticket_id = ticket.id

    def tearDown(self):
        self.engine.dispose()

    def test_provider_failure_preserves_ticket_and_never_uses_legacy(self):
        with patch('services.document_workflow_service.retrieve_document_chunks', side_effect=RuntimeError('fake')) as retrieve:
            result = run_document_workflow(engine=self.engine, ticket_id=self.ticket_id,
                                          analyze=Mock(side_effect=RuntimeError('fake')))
        self.assertEqual(result.analysis.status, 'failed')
        self.assertEqual(result.retrieval.status, 'failed')
        self.assertEqual(result.reply.status, 'skipped')
        retrieve.assert_called_once()
        with Session(self.engine) as session:
            ticket = session.get(Ticket, self.ticket_id)
            self.assertEqual(ticket.status, 'open')
            self.assertEqual(ticket.final_response, '')
        with patch.dict(os.environ, {'RAG_MODE': 'document'}), patch.object(main, 'run_document_workflow', return_value=result) as workflow, patch.object(main, 'run_ticket_ai_workflow') as legacy:
            with Session(self.engine) as session:
                main.execute_ai_workflow(session, self.ticket_id)
            workflow.assert_called_once()
            legacy.assert_not_called()

    def test_resolved_guard_runs_before_provider(self):
        with Session(self.engine) as session:
            ticket = session.get(Ticket, self.ticket_id)
            ticket.status = 'resolved'
            session.add(ticket)
            session.commit()
        provider = Mock()
        with self.assertRaises(ResolvedTicketAiConflict):
            run_document_workflow(engine=self.engine, ticket_id=self.ticket_id, analyze=provider)
        provider.assert_not_called()

    def test_draft_exception_after_retrieval_preserves_open_ticket(self):
        with patch('services.document_workflow_service.retrieve_document_chunks',
                   return_value=SimpleNamespace(results=[], corpus_fingerprint='fake', query_input_hash='fake')), \
             patch('services.document_workflow_service.persist_retrieval', return_value='saved-run'), \
             patch('services.document_workflow_service.generate_and_save_document_draft',
                   side_effect=RuntimeError('fake generation failure')) as generate, \
             patch.object(main, 'send_email_reply_and_resolve') as send:
            result = run_document_workflow(engine=self.engine, ticket_id=self.ticket_id)
        self.assertEqual(result.analysis.status, 'skipped')
        self.assertEqual(result.retrieval.status, 'succeeded')
        self.assertEqual(result.reply.status, 'failed')
        generate.assert_called_once_with(engine=self.engine, ticket_id=self.ticket_id, run_id='saved-run')
        send.assert_not_called()
        with Session(self.engine) as session:
            ticket = session.get(Ticket, self.ticket_id)
            self.assertEqual(ticket.status, 'open')
            self.assertEqual(ticket.ai_suggested_reply, '')
            self.assertEqual(ticket.final_response, '')

    def test_document_startup_refuses_sqlite_before_schema_creation(self):
        async def start():
            async with main.lifespan(main.app):
                self.fail('SQLite must not start in document mode')
        with patch.dict(os.environ, {'RAG_MODE': 'document'}), patch('database.engine', self.engine), patch.object(main, 'create_db_and_tables') as create:
            with self.assertRaises(RuntimeError):
                asyncio.run(start())
            create.assert_not_called()
