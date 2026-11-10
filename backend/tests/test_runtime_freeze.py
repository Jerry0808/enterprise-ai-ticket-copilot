"""Formal release boundaries, isolated SQLite persistence. No paid APIs."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select
import main
from support import BackendTestCase
from document_rag_models import DocumentRagModel, DocumentRagDraft, DocumentRetrievalRun, KnowledgeChunk, KnowledgeDocument, utc_now
from quality_models import QualityModel, QualityEvaluation
from services.document_retrieval_service import RetrievedChunk, persist_retrieval, sources_for_run
from services.document_reply_service import DraftRepresentations, generate_and_save_document_draft
from services.document_workflow_service import document_context, document_contexts


class RuntimeFreezeTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        DocumentRagModel.metadata.create_all(self.engine)
        QualityModel.metadata.create_all(self.engine)

    def source(self):
        ticket = self.create_ticket()
        with Session(self.engine) as session:
            doc = KnowledgeDocument(company="Synthetic", document_key="test", title="Policy",
                document_type="policy", filename="test.pdf", version="1", file_hash="a" * 64)
            session.add(doc); session.commit()
            chunk = KnowledgeChunk(document_id=doc.id, chunk_index=0, page_start=1, page_end=1,
                section_title="Condition", content="Only after approval.", content_hash="b" * 64,
                applicability="core", scope_note="test", embedding=[1.] * 3072, embedded_at=utc_now())
            session.add(chunk); session.commit()
            source = RetrievedChunk(str(chunk.id), str(doc.id), doc.title, doc.version, chunk.section_title,
                1, 1, "policy", .9, "S1", chunk.content)
        run_id = persist_retrieval(self.engine, ticket.id, [source], "c" * 64, "d" * 64)
        return ticket, run_id, source

    def draft(self):
        ticket, run_id, source = self.source()
        draft_id = generate_and_save_document_draft(self.engine, ticket.id, run_id,
            generate=lambda *_: DraftRepresentations("Only after approval.[S1]", "Only after approval."))
        return ticket, draft_id, run_id, source

    def test_retired_endpoints_are_not_mounted_even_if_old_flag_is_enabled(self):
        with patch.dict(os.environ, {"QUALITY_EVALUATION_ENABLED": "true"}):
            for path in ("/quality/summary", "/quality/tickets/1", "/tickets/1/drafts/00000000-0000-0000-0000-000000000000/proofread"):
                self.assertEqual(self.client.get(path).status_code, 404)
            self.assertFalse(self.client.get("/demo/config").json()["quality_enabled"])

    def test_formal_generation_never_enqueues_quality_even_with_old_flag(self):
        with patch.dict(os.environ, {"QUALITY_EVALUATION_ENABLED": "true"}), patch("services.quality_task_service.enqueue_evaluation") as enqueue:
            _, draft_id, _, _ = self.draft()
            enqueue.assert_not_called()
        with Session(self.engine) as session:
            self.assertIsNotNone(session.get(DocumentRagDraft, draft_id))
            self.assertEqual(session.exec(select(QualityEvaluation)).all(), [])

    def test_rules_persist_idempotently_without_any_model(self):
        ticket, draft_id, _, _ = self.draft()
        path = f"/tickets/{ticket.id}/drafts/{draft_id}/quality-check"
        with patch("services.draft_quality_check_service.evaluate") as ai:
            first = self.client.post(path)
            second = self.client.post(path)
            saved = self.client.get(path)
            ai.assert_not_called()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(first.json(), saved.json())
        self.assertFalse(saved.json()["semantic_enabled"])
        self.assertEqual(saved.json()["evaluation"]["result"]["semantic_issues"], [])
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(QualityEvaluation)).all()), 1)

    def test_cross_ticket_draft_is_rejected_for_read_and_write(self):
        _, draft_id, _, _ = self.draft()
        other = self.create_ticket()
        path = f"/tickets/{other.id}/drafts/{draft_id}/quality-check"
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.post(path).status_code, 404)

    def test_source_projection_excludes_embedding_and_preserves_all_evidence(self):
        _, run_id, expected = self.source()
        statements = []
        def capture(conn, cursor, statement, *args):
            statements.append(statement)
        event.listen(self.engine, "before_cursor_execute", capture)
        try:
            with Session(self.engine) as session:
                self.assertEqual(sources_for_run(session, run_id), [expected])
        finally:
            event.remove(self.engine, "before_cursor_execute", capture)
        self.assertEqual(len(statements), 1)
        self.assertNotIn("embedding", statements[0])

    def test_display_rejects_corrupt_cross_ticket_retrieval_reference(self):
        ticket, draft_id, _, _ = self.draft()
        other = self.create_ticket()
        with Session(self.engine) as session:
            wrong_run = DocumentRetrievalRun(ticket_id=other.id)
            session.add(wrong_run); session.commit()
            draft = session.get(DocumentRagDraft, draft_id)
            draft.retrieval_run_id = wrong_run.id
            session.add(draft); session.commit()
            for read in (lambda: document_context(session, ticket.id), lambda: document_contexts(session, [ticket.id])):
                with self.assertRaisesRegex(ValueError, "provenance mismatch"):
                    read()

    def test_health_is_database_readiness_not_just_process_liveness(self):
        self.assertTrue(self.client.get("/health").json()["database_ready"])
        with patch.object(Session, "exec", side_effect=OperationalError("sensitive", {}, Exception("secret"))):
            failed = self.client.get("/health")
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json(), {"detail": "Database unavailable"})

    def test_fresh_formal_import_has_no_quality_engines_or_worker(self):
        env = os.environ.copy()
        env.update(DATABASE_URL="sqlite://", GOOGLE_API_KEY="offline-test", GEMINI_API_KEY="offline-test")
        code = "import main,sys; assert not any(k in sys.modules for k in ['quality_api','services.quality_task_service','services.quality_evaluation_service','services.draft_quality_check_service','services.quality_review_service'])"
        subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=20)
