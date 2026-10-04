"""Opt-in document RAG schema. No engine, application startup or external calls.

Tables use separate metadata, leaving legacy create_all untouched even after
import. SQLite JSON is a test storage format, not vector retrieval.
"""
from datetime import date, datetime, timezone
import json
import struct
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, JSON, MetaData, UniqueConstraint
from sqlalchemy.types import TypeDecorator, UserDefinedType
from sqlmodel import Field, SQLModel

from models import Ticket
from services.embedding_validation import validate_embedding_vector


DOCUMENT_EMBEDDING_DIMENSION = 3072


class _PostgresVector(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kwargs):
        return f"vector({DOCUMENT_EMBEDDING_DIMENSION})"


class DocumentEmbedding(TypeDecorator):
    """Minimal text-format vector adapter; live PostgreSQL QA is still required."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_PostgresVector())
        if dialect.name == "sqlite":
            return dialect.type_descriptor(JSON(none_as_null=True))
        raise ValueError("Document embeddings support PostgreSQL and SQLite only")

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        vector = validate_embedding_vector(value, dimension=DOCUMENT_EMBEDDING_DIMENSION)
        if any(abs(item) > 3.4028234663852886e38 for item in vector):
            raise ValueError("Embedding elements must be finite float32 values")
        # Match pgvector float32 storage, including underflow, in SQLite tests.
        vector = [struct.unpack("!f", struct.pack("!f", item))[0] for item in vector]
        if not any(vector):
            raise ValueError("Cosine embedding must not be zero")
        return json.dumps(vector, separators=(",", ":"), allow_nan=False) if dialect.name == "postgresql" else vector

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        # No psycopg vector adapter is registered by this schema module.
        return json.loads(value) if isinstance(value, str) else list(value)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def timestamp_column() -> Column:
    return Column(DateTime(timezone=True), nullable=False)


class DocumentRagModel(SQLModel):
    metadata = MetaData()


class KnowledgeDocument(DocumentRagModel, table=True):
    __tablename__ = "knowledge_document"
    __table_args__ = (
        UniqueConstraint("company", "document_key", "version", name="uq_document_version"),
        UniqueConstraint("company", "document_key", "file_hash", name="uq_document_file"),
        CheckConstraint("length(file_hash) = 64", name="ck_document_hash"),
        CheckConstraint("length(trim(company)) > 0 AND length(trim(document_key)) > 0 AND length(trim(title)) > 0 AND length(trim(filename)) > 0 AND length(trim(version)) > 0", name="ck_document_required"),
        CheckConstraint("document_type IN ('policy', 'reference', 'sop')", name="ck_document_type"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    company: str
    document_key: str
    title: str
    document_type: str
    filename: str
    version: str
    effective_date: date | None = None
    file_hash: str
    ingested_at: datetime = Field(default_factory=utc_now, sa_column=timestamp_column())
    is_active: bool = False
    expected_chunk_count: int = 0
    corpus_artifact_hash: str | None = None


class KnowledgeChunk(DocumentRagModel, table=True):
    __tablename__ = "knowledge_chunk"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunk_index"),
        CheckConstraint("chunk_index >= 0 AND chunk_index = CAST(chunk_index AS INTEGER)", name="ck_chunk_index"),
        CheckConstraint("page_start >= 1 AND page_end >= page_start AND page_start = CAST(page_start AS INTEGER) AND page_end = CAST(page_end AS INTEGER)", name="ck_chunk_pages"),
        CheckConstraint("length(trim(content)) > 0 AND length(content_hash) = 64", name="ck_chunk_content"),
        CheckConstraint("applicability IN ('core', 'mixed_legacy_context', 'legacy_evaluation_only', 'internal_agent_only')", name="ck_chunk_scope"),
        CheckConstraint("embedding_dimension = 3072 AND embedding_model = 'gemini-embedding-001' AND embedding_task_type = 'RETRIEVAL_DOCUMENT'", name="ck_chunk_embedding_config"),
        CheckConstraint("(embedding IS NULL AND embedded_at IS NULL) OR (embedding IS NOT NULL AND embedded_at IS NOT NULL)", name="ck_chunk_embedding_state"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    document_id: UUID = Field(foreign_key="knowledge_document.id", index=True)
    chunk_index: int
    page_start: int
    page_end: int
    section_title: str
    content: str
    content_hash: str
    applicability: str
    scope_note: str
    embedding: list[float] | None = Field(default=None, sa_column=Column(DocumentEmbedding(), nullable=True))
    embedding_model: str = "gemini-embedding-001"
    embedding_dimension: int = DOCUMENT_EMBEDDING_DIMENSION
    embedding_task_type: str = "RETRIEVAL_DOCUMENT"
    embedded_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    source_chunk_key: str | None = Field(default=None, unique=True)
    provenance: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    embedding_input_hash: str | None = None


class DocumentRetrievalRun(DocumentRagModel, table=True):
    __tablename__ = "document_retrieval_run"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    # Direct column reference resolves the legacy FK across separate metadata.
    ticket_id: int = Field(sa_column=Column(Integer, ForeignKey(Ticket.__table__.c.id), nullable=False, index=True))
    retrieved_at: datetime = Field(default_factory=utc_now, sa_column=timestamp_column())
    retrieval_config: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    corpus_fingerprint: str | None = None
    query_input_hash: str | None = None


class TicketKnowledgeChunk(DocumentRagModel, table=True):
    __tablename__ = "ticket_knowledge_chunk"
    __table_args__ = (
        UniqueConstraint("retrieval_run_id", "rank", name="uq_run_rank"),
        UniqueConstraint("retrieval_run_id", "source_label", name="uq_run_source_label"),
        CheckConstraint("rank >= 1 AND rank = CAST(rank AS INTEGER)", name="ck_evidence_rank"),
        CheckConstraint("similarity >= -1 AND similarity <= 1", name="ck_evidence_similarity"),
        CheckConstraint("source_label = ('S' || CAST(rank AS VARCHAR))", name="ck_evidence_label"),
    )

    retrieval_run_id: UUID = Field(foreign_key="document_retrieval_run.id", primary_key=True)
    chunk_id: UUID = Field(foreign_key="knowledge_chunk.id", primary_key=True)
    rank: int
    similarity: float
    source_label: str


class DocumentRagDraft(DocumentRagModel, table=True):
    """Immutable generation → immutable retrieval run, not approval/audit state."""
    __tablename__ = "document_rag_draft"
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    ticket_id: int = Field(sa_column=Column(Integer, ForeignKey(Ticket.__table__.c.id), nullable=False, index=True))
    retrieval_run_id: UUID = Field(foreign_key="document_retrieval_run.id", index=True)
    internal_reply: str
    customer_reply: str
    model: str
    prompt_version: str
    generated_at: datetime = Field(default_factory=utc_now, sa_column=timestamp_column())
