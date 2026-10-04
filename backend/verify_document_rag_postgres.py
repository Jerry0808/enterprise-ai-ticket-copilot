"""Opt-in Phase 5-1 live verification, restricted to the isolated local database.

Creates schema but leaves no application fixture rows. No AI or retrieval calls.
Credentials are supplied through a dedicated environment variable, never printed.
"""
import json
import math
import os
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, create_engine

from document_rag_models import (
    DocumentRagModel, DocumentRetrievalRun, KnowledgeChunk, KnowledgeDocument, utc_now,
)
from models import Ticket


ENVIRONMENT_VARIABLE = "DOCUMENT_RAG_PHASE5_DATABASE_URL"


def checked_url(value):
    try:
        url = make_url(value)
    except Exception:
        raise ValueError("Invalid isolated verification target") from None
    if (url.drivername != "postgresql+psycopg"
            or url.host not in {"localhost", "127.0.0.1"}
            or url.port != 5433
            or url.database != "ticket_copilot_rag_phase5"
            or url.query):
        raise ValueError("Only local Phase 5 PostgreSQL on port 5433 is allowed")
    return url


def rejected(session, record, expected_code):
    """Test a real database constraint inside a savepoint, without retaining rows."""
    try:
        with session.begin_nested():
            session.add(record)
            session.flush()
    except IntegrityError as exc:
        assert getattr(exc.orig, "sqlstate", None) == expected_code
        return
    raise AssertionError("Expected database constraint did not reject the fixture")


def verify(value):
    engine = create_engine(checked_url(value), echo=False, hide_parameters=True)
    report = {}
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            report["postgresql_version"] = connection.scalar(text("SHOW server_version"))
            report["pgvector_version"] = connection.scalar(text(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        Ticket.__table__.create(engine, checkfirst=True)
        DocumentRagModel.metadata.create_all(engine)
        expected = set(DocumentRagModel.metadata.tables) | {"ticket"}
        assert expected.issubset(set(inspect(engine).get_table_names()))
        report["tables"] = sorted(expected)
        with engine.connect() as connection:
            vector_type = connection.scalar(text(
                "SELECT format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
                "WHERE a.attrelid = 'knowledge_chunk'::regclass AND a.attname = 'embedding'"))
            assert vector_type == "vector(3072)"
            report["embedding_column"] = vector_type
        foreign_keys = inspect(engine).get_foreign_keys("document_retrieval_run")
        assert any(fk["constrained_columns"] == ["ticket_id"]
                   and fk["referred_table"] == "ticket"
                   and fk["referred_columns"] == ["id"] for fk in foreign_keys)
        report["cross_metadata_ticket_fk"] = "PASS"

        vector = [1.0, 0.25, -0.5] + [0.0] * 3069
        # A PostgreSQL temporary table isolates the committed storage probe from
        # application data. Closing this connection removes the temporary table.
        with engine.connect() as connection:
            connection.execute(text(
                "CREATE TEMP TABLE phase5_vector_probe (embedding vector(3072))"))
            connection.execute(text(
                "INSERT INTO phase5_vector_probe VALUES (CAST(:embedding AS vector))"),
                {"embedding": json.dumps(vector)})
            connection.commit()
            stored = json.loads(connection.scalar(text(
                "SELECT embedding::text FROM phase5_vector_probe")))
            assert stored == vector and all(math.isfinite(item) for item in stored)
            report["committed_vector_roundtrip"] = "PASS"

        key = "phase5-probe-" + uuid4().hex
        with Session(engine) as session:
            document = KnowledgeDocument(company="SyntheticVerification", document_key=key,
                title="Synthetic storage probe", document_type="policy", filename="probe.pdf",
                version="1", file_hash="a" * 64)
            session.add(document)
            session.flush()
            chunk = KnowledgeChunk(document_id=document.id, chunk_index=0, page_start=1,
                page_end=1, section_title="Probe", content="Synthetic storage probe only.",
                content_hash="b" * 64, applicability="core", scope_note="Verification",
                embedding=vector, embedded_at=utc_now())
            session.add(chunk)
            session.flush()
            session.expire(chunk)
            assert chunk.embedding == vector
            report["orm_vector_roundtrip"] = "PASS"
            rejected(session, KnowledgeDocument(company=document.company, document_key=key,
                title=document.title, document_type="policy", filename="probe.pdf",
                version="1", file_hash="c" * 64), "23505")
            chunk_values = dict(chunk_index=1, page_start=1, page_end=1,
                section_title="Probe", content="Synthetic probe", content_hash="d" * 64,
                applicability="core", scope_note="Verification")
            rejected(session, KnowledgeChunk(document_id=uuid4(), **chunk_values), "23503")
            rejected(session, KnowledgeChunk(document_id=document.id,
                **(chunk_values | {"chunk_index": -1})), "23514")
            assert session.get(Ticket, -1) is None
            rejected(session, DocumentRetrievalRun(ticket_id=-1), "23503")
            session.rollback()
            assert session.get(KnowledgeDocument, document.id) is None
            assert session.get(KnowledgeChunk, chunk.id) is None
            report["constraints_and_fixture_rollback"] = "PASS"
        report["external_ai_calls"] = 0
        return report
    finally:
        engine.dispose()


def main():
    try:
        report = verify(os.environ.get(ENVIRONMENT_VARIABLE, ""))
    except Exception as exc:
        # Do not print exception text, URL, parameters or traceback.
        print(json.dumps({"status": "FAILED", "exception_type": type(exc).__name__}))
        return 1
    print(json.dumps({"status": "PASS", **report}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
