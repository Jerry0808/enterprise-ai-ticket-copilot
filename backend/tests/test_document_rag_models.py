"""Isolated schema contracts. No PostgreSQL connection or external AI calls."""
from datetime import datetime, timezone
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid4

from sqlalchemy import event, inspect
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.schema import CreateTable
from sqlmodel import Session, SQLModel, create_engine, select

from document_rag_models import (
    DocumentEmbedding, DocumentRagModel, DocumentRetrievalRun,
    KnowledgeChunk, KnowledgeDocument, TicketKnowledgeChunk,
)
from models import KnowledgeEntry, Ticket, TicketKnowledge


class DocumentRagModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        SQLModel.metadata.create_all(self.engine)
        DocumentRagModel.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.ticket = Ticket(subject="合成付款問題", description="付款仍在處理中", channel="web form")
        self.document = self.make_document()
        self.session.add_all([self.ticket, self.document])
        self.session.commit()
        self.chunk = self.make_chunk()
        self.session.add(self.chunk)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def make_document(self, **changes):
        values = dict(company="NovaShop", document_key="payment_policy", title="付款政策",
                      document_type="policy", filename="payment_policy.pdf", version="1.0.0", file_hash="a" * 64)
        return KnowledgeDocument(**(values | changes))

    def make_chunk(self, **changes):
        values = dict(document_id=self.document.id, chunk_index=0, page_start=1, page_end=1,
                      section_title="付款處理中", content="未確認付款狀態前，不得承諾完成時間。",
                      content_hash="b" * 64, applicability="core", scope_note="合成政策參考")
        return KnowledgeChunk(**(values | changes))

    def rejected(self, value):
        self.session.add(value)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_metadata_is_isolated_and_import_has_no_database_side_effects(self):
        new_tables = set(DocumentRagModel.metadata.tables)
        self.assertEqual(len(new_tables), 5)
        self.assertTrue(new_tables.isdisjoint(SQLModel.metadata.tables))
        result = subprocess.run([sys.executable, "-B", "-c",
            "import sys; from sqlmodel import SQLModel; import models; before=set(SQLModel.metadata.tables); import document_rag_models; assert before==set(SQLModel.metadata.tables); assert not {'database','main','google.genai'}.intersection(sys.modules)"],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sqlite_roundtrip_retains_scope_pages_and_unembedded_state(self):
        self.session.expire_all()
        chunk = self.session.get(KnowledgeChunk, self.chunk.id)
        self.assertEqual(chunk.content, "未確認付款狀態前，不得承諾完成時間。")
        self.assertEqual((chunk.page_start, chunk.page_end), (1, 1))
        self.assertEqual(chunk.applicability, "core")
        self.assertIsNone(chunk.embedding)
        self.assertIsNone(chunk.embedded_at)
        self.assertFalse(self.document.is_active)
        self.assertIsNone(self.document.effective_date)

    def test_legacy_create_all_never_creates_document_tables_after_import(self):
        isolated = create_engine("sqlite://")
        try:
            SQLModel.metadata.create_all(isolated)
            tables = set(inspect(isolated).get_table_names())
            self.assertTrue(tables.isdisjoint(DocumentRagModel.metadata.tables))
            self.assertIn("ticket_knowledge", tables)
        finally:
            isolated.dispose()

    def test_document_version_and_file_idempotency_constraints(self):
        self.rejected(self.make_document(file_hash="c" * 64))
        self.rejected(self.make_document(version="1.0.1"))
        newer = self.make_document(version="1.0.1", file_hash="c" * 64)
        self.session.add(newer)
        self.session.commit()
        self.assertEqual(len(self.session.exec(select(KnowledgeDocument)).all()), 2)
        for changes in ({"company": " "}, {"file_hash": "short"}, {"document_type": "unknown"}):
            with self.subTest(changes=changes):
                self.rejected(self.make_document(**(dict(version="invalid", file_hash="d" * 64) | changes)))

    def test_chunk_constraints_and_foreign_keys(self):
        invalid = [dict(chunk_index=0), dict(chunk_index=-1), dict(page_start=0), dict(page_end=0),
                   dict(content=" "), dict(content_hash="short"), dict(document_id=uuid4()), dict(applicability="unknown"),
                   dict(chunk_index=1.5), dict(page_start=1.5, page_end=2)]
        for changes in invalid:
            with self.subTest(changes=changes):
                self.rejected(self.make_chunk(**(dict(chunk_index=1) | changes)))

    def test_retrieval_batches_preserve_independent_evidence_and_legacy_links(self):
        article = KnowledgeEntry(id="KB-SYNTHETIC", title="合成知識", category="Payment", content="合成原文")
        self.session.add(article)
        self.session.commit()
        self.session.add(TicketKnowledge(ticket_id=self.ticket.id, knowledge_id=article.id))
        runs = [DocumentRetrievalRun(ticket_id=self.ticket.id) for _ in range(2)]
        self.session.add_all(runs)
        self.session.commit()
        for rank, run in enumerate(runs, 1):
            self.session.add(TicketKnowledgeChunk(retrieval_run_id=run.id, chunk_id=self.chunk.id,
                                                  rank=rank, similarity=0.8, source_label=f"S{rank}"))
        self.session.commit()
        self.assertEqual(len(self.session.exec(select(TicketKnowledgeChunk)).all()), 2)
        self.assertEqual(len(self.session.exec(select(TicketKnowledge)).all()), 1)
        self.assertEqual(self.session.get(Ticket, self.ticket.id).status, "open")
        self.rejected(DocumentRetrievalRun(ticket_id=99999))

    def test_evidence_constraints_and_referenced_sources_cannot_be_deleted(self):
        run = DocumentRetrievalRun(ticket_id=self.ticket.id)
        self.session.add(run)
        self.session.commit()
        base = dict(retrieval_run_id=run.id, chunk_id=self.chunk.id, rank=1, similarity=0.8, source_label="S1")
        for changes in (dict(rank=0), dict(rank=1.5, source_label="S1.5"), dict(similarity=1.1), dict(similarity=-1.1),
                        dict(source_label="S8"), dict(chunk_id=uuid4()), dict(retrieval_run_id=uuid4())):
            with self.subTest(changes=changes):
                self.rejected(TicketKnowledgeChunk(**(base | changes)))
        self.session.add(TicketKnowledgeChunk(**base))
        self.session.commit()
        other = self.make_chunk(chunk_index=1)
        self.session.add(other)
        self.session.commit()
        self.rejected(TicketKnowledgeChunk(**(base | dict(chunk_id=other.id))))
        self.session.delete(self.chunk)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()
        self.session.delete(self.document)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_synthetic_embedding_storage_and_state_constraints(self):
        vector = [1.0] + [0.0] * 3071
        self.chunk.embedding = vector
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()
        self.chunk.embedding = vector
        self.chunk.embedded_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.expire_all()
        self.assertEqual(self.session.get(KnowledgeChunk, self.chunk.id).embedding, vector)
        self.rejected(self.make_chunk(chunk_index=1, embedding_dimension=512))
        self.rejected(self.make_chunk(chunk_index=1, embedding_model="other"))

    def test_embedding_adapter_rejects_invalid_values_without_provider_calls(self):
        adapter = DocumentEmbedding()
        valid = [1.0] + [0.0] * 3071
        for dialect in (sqlite.dialect(), postgresql.dialect()):
            encoded = adapter.process_bind_param(valid, dialect)
            self.assertEqual(adapter.process_result_value(encoded, dialect), valid)
            for value in ([1.0], [0.0] * 3072, [float("nan")] + valid[1:],
                          [float("inf")] + valid[1:], [1e40] + valid[1:], [1e-50] + valid[1:],
                          [True] + valid[1:], ["1"] + valid[1:]):
                with self.subTest(dialect=dialect.name, kind=type(value[0]).__name__), self.assertRaises(ValueError):
                    adapter.process_bind_param(value, dialect)
        self.chunk.embedding = [1.0]
        self.chunk.embedded_at = datetime.now(timezone.utc)
        with self.assertRaises(StatementError):
            self.session.commit()
        self.session.rollback()

    def test_postgresql_ddl_has_vector_and_utc_timestamp_without_approximate_indexes(self):
        ddl = "\n".join(str(CreateTable(table).compile(dialect=postgresql.dialect()))
                        for table in DocumentRagModel.metadata.sorted_tables)
        self.assertIn("vector(3072)", ddl)
        self.assertIn("TIMESTAMP WITH TIME ZONE", ddl)
        self.assertIn("REFERENCES ticket (id)", ddl)
        self.assertNotIn("hnsw", ddl.lower())
        self.assertNotIn("ivfflat", ddl.lower())
        self.assertEqual(set(inspect(self.engine).get_table_names()) - set(SQLModel.metadata.tables),
                         set(DocumentRagModel.metadata.tables))
