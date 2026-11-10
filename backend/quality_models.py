"""Additive quality/demo tables; no startup DDL and no changes to knowledge."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, JSON, MetaData, UniqueConstraint, Uuid
from sqlmodel import Field, SQLModel

from document_rag_models import DocumentRagDraft, DocumentRetrievalRun, timestamp_column, utc_now
from models import Ticket


class QualityModel(SQLModel):
    metadata = MetaData()


class QualityEvaluation(QualityModel, table=True):
    __tablename__ = "quality_evaluation"
    __table_args__ = (
        UniqueConstraint("draft_id", "rule_version", name="uq_quality_draft_rule"),
        CheckConstraint("status IN ('pending','running','completed','failed')", name="ck_quality_status"),
        CheckConstraint("attempts >= 0 AND attempts <= 2", name="ck_quality_attempts"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="ck_quality_score"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    ticket_id: int = Field(sa_column=Column(Integer, ForeignKey(Ticket.__table__.c.id), nullable=False, index=True))
    draft_id: UUID = Field(sa_column=Column(Uuid, ForeignKey(DocumentRagDraft.__table__.c.id), nullable=False, index=True))
    retrieval_run_id: UUID = Field(sa_column=Column(Uuid, ForeignKey(DocumentRetrievalRun.__table__.c.id), nullable=False))
    generation_model: str
    rule_version: str
    status: str = "pending"
    attempts: int = 0
    claim_token: UUID | None = None
    evaluator_model: str | None = None
    deployment_name: str | None = None
    result: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    score: float | None = None
    major_risk: bool = False
    error_type: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    llm_latency_ms: float | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_column=timestamp_column())
    started_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    finished_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class DemoSubmission(QualityModel, table=True):
    """Human-triggered simulation receipt, explicitly NOT an SMTP delivery."""
    __tablename__ = "demo_submission"
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    ticket_id: int = Field(sa_column=Column(Integer, ForeignKey(Ticket.__table__.c.id), nullable=False, unique=True))
    final_response: str
    response_origin: str
    submitted_at: datetime = Field(default_factory=utc_now, sa_column=timestamp_column())


class AiDailyBudget(QualityModel, table=True):
    """Atomic request reservations, including failed/unknown attempts; not billing."""
    __tablename__ = "ai_daily_budget"
    day_and_kind: str = Field(primary_key=True)
    reserved: int = 0


QUALITY_TABLES = [QualityEvaluation.__table__, DemoSubmission.__table__, AiDailyBudget.__table__]
