import asyncio
import os
import unittest
from unittest.mock import Mock, patch

from sqlmodel import Session, create_engine

import main
from document_rag_models import DocumentRagModel
from models import Ticket
from services.document_workflow_service import run_document_workflow
from services.ticket_ai_workflow_service import ResolvedTicketAiConflict


class DocumentWorkflowTests(unittest.TestCase):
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

    def test_document_startup_refuses_sqlite_before_schema_creation(self):
        async def start():
            async with main.lifespan(main.app):
                self.fail('SQLite must not start in document mode')
        with patch.dict(os.environ, {'RAG_MODE': 'document'}), patch('database.engine', self.engine), patch.object(main, 'create_db_and_tables') as create:
            with self.assertRaises(RuntimeError):
                asyncio.run(start())
            create.assert_not_called()
