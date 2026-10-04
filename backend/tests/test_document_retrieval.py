import unittest
from uuid import uuid4

from sqlmodel import Session, create_engine

from document_rag_models import DocumentRagModel, KnowledgeDocument, KnowledgeChunk, DocumentRetrievalRun
from models import Ticket
from services.document_retrieval_service import RetrievedChunk, persist_retrieval, retrieve_document_chunks, sources_for_run
from services.ticket_ai_workflow_service import ResolvedTicketAiConflict


class DocumentEvidenceTests(unittest.TestCase):
    def test_retrieval_refuses_sqlite_before_external_call(self):
        engine = create_engine("sqlite://")
        try:
            with self.assertRaises(ValueError):
                retrieve_document_chunks(engine=engine, ticket=Ticket(subject="合成", description="付款", channel="web form"),
                                         embed_query=lambda text: self.fail("must not call provider"))
        finally:
            engine.dispose()

    def test_runs_are_append_only_and_sources_stay_bound(self):
        # SQLite covers evidence bookkeeping only, never vector search acceptance.
        engine = create_engine("sqlite://")
        Ticket.__table__.create(engine)
        DocumentRagModel.metadata.create_all(engine)
        with Session(engine) as session:
            ticket = Ticket(subject="合成", description="付款", channel="web form")
            document = KnowledgeDocument(company="NovaShop", document_key="payment", title="付款", document_type="policy",
                                         filename="payment.pdf", version="2", file_hash="a" * 64)
            session.add_all([ticket, document])
            session.commit()
            chunk = KnowledgeChunk(document_id=document.id, chunk_index=0, page_start=1, page_end=2,
                section_title="條件", content="如確認異常才處理。", content_hash="b" * 64,
                applicability="core", scope_note="synthetic")
            session.add(chunk)
            session.commit()
            result = RetrievedChunk(str(chunk.id), str(document.id), "付款", "2", "條件", 1, 2,
                                    "policy", .9, "S1", chunk.content)
            ticket_id = ticket.id
        first = persist_retrieval(engine, ticket_id, [result], "a" * 64, "b" * 64)
        second = persist_retrieval(engine, ticket_id, [result], "c" * 64, "d" * 64)
        self.assertNotEqual(first, second)
        with Session(engine) as session:
            self.assertEqual(sources_for_run(session, first)[0].content, result.content)
            self.assertEqual(session.get(DocumentRetrievalRun, first).corpus_fingerprint, "a" * 64)
            ticket = session.get(Ticket, ticket_id)
            ticket.status = "resolved"
            session.add(ticket)
            session.commit()
        with self.assertRaises(ResolvedTicketAiConflict):
            persist_retrieval(engine, ticket_id, [result], "a" * 64, "b" * 64)
        engine.dispose()
