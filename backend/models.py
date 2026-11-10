from datetime import datetime, timezone
from typing import Literal

from pydantic import ConfigDict, field_validator
from sqlmodel import SQLModel, Field


CANONICAL_CHANNELS = (
    "phone",
    "email",
    "web form",
    "live chat",
    "social",
    "app message",
)


class TicketBase(SQLModel):
    customer_name: str = ""
    customer_email: str = ""

    subject: str
    description: str
    channel: str

    category: str = "Other"
    priority: str = "medium"
    status: str = "open"

    ai_summary: str = ""
    ai_suggested_reply: str = ""

    final_response: str = ""
    was_human_edited: bool = False
    used_ai_suggestion: bool = False


class Ticket(TicketBase, table=True):
    id: int | None = Field(default=None, primary_key=True)

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class TicketCreate(SQLModel):
    """Client-owned fields accepted when a ticket first enters the system."""

    model_config = ConfigDict(extra="forbid")

    customer_name: str = ""
    customer_email: str = ""
    subject: str
    description: str
    channel: str

    @field_validator("subject", "description")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("required ticket text must not be blank")
        return value

    @field_validator("channel", mode="before")
    @classmethod
    def normalize_channel(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("channel must be a string")

        normalized = " ".join(
            value.strip().lower().replace("_", " ").split()
        )

        if normalized not in CANONICAL_CHANNELS:
            supported = ", ".join(CANONICAL_CHANNELS)
            raise ValueError(
                f"unsupported channel; expected one of: {supported}"
            )

        return normalized


class TicketResolveRequest(SQLModel):
    """Human-approved content required to complete an open ticket."""

    model_config = ConfigDict(extra="forbid")

    final_response: str
    response_origin: Literal["manual", "ai_direct", "ai_edited"] | None = None

    @field_validator("final_response")
    @classmethod
    def validate_final_response(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError("final_response must not be empty")

        return normalized


class DocumentSourcePublic(SQLModel):
    id: str
    title: str
    category: str
    content: str
    source_label: str | None = None
    document_version: str | None = None
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    source_type: str | None = None


class DocumentContextPublic(SQLModel):
    mode: Literal["document"] = "document"
    generation_id: str | None = None
    retrieval_run_id: str | None = None
    internal_reply: str | None = None
    sources: list[DocumentSourcePublic] = Field(default_factory=list)


class TicketPublic(TicketBase):
    id: int
    created_at: datetime
    email_delivery_submitted: bool = False
    email_delivery_submitted_at: datetime | None = None
    document_context: DocumentContextPublic | None = None
    demo_submission: bool = False
    ai_draft_status: Literal["pending", "running", "ready", "failed", "unknown"] | None = None

    @field_validator("created_at")
    @classmethod
    def normalize_created_at_utc(cls, value: datetime) -> datetime:
        # Ticket writes UTC, but its historical timestamp column drops tzinfo.
        # Restore the timezone at the response boundary, not by shifting DB data.
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class EmailMessage(SQLModel, table=True):
    """Inbound provider metadata kept separate from the canonical Ticket."""

    __tablename__ = "email_message"

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: int = Field(foreign_key="ticket.id", index=True)
    provider_message_id: str = Field(unique=True, index=True)
    provider_thread_id: str
    direction: str = "inbound"
    sender_email: str
    received_at: datetime


class EmailThreadContext(SQLModel, table=True):
    """Standard RFC threading headers captured for a new inbound message."""

    __tablename__ = "email_thread_context"

    id: int | None = Field(default=None, primary_key=True)
    email_message_id: int = Field(
        foreign_key="email_message.id",
        unique=True,
        index=True,
    )
    rfc_message_id: str = Field(unique=True, index=True)
    references_header: str = ""


class EmailOutboundDelivery(SQLModel, table=True):
    """Audit evidence for one successfully submitted outbound Email."""

    __tablename__ = "email_outbound_delivery"

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: int = Field(
        foreign_key="ticket.id",
        unique=True,
        index=True,
    )
    inbound_email_message_id: int = Field(
        foreign_key="email_message.id",
        index=True,
    )
    direction: str = "outbound"
    recipient_email: str
    subject: str
    plain_text_body: str
    rfc_message_id: str = Field(unique=True, index=True)
    in_reply_to: str = ""
    references_header: str = ""
    submitted_at: datetime


class EmailOutboundDeliveryPublic(SQLModel):
    id: int
    ticket_id: int
    recipient_email: str
    subject: str
    rfc_message_id: str
    in_reply_to: str
    submitted_at: datetime


class EmailSendAndResolveResponse(SQLModel):
    ticket: TicketPublic
    delivery: EmailOutboundDeliveryPublic


class EmailInboundSyncResponse(SQLModel):
    fetched: int
    created: int
    skipped_duplicates: int
    skipped_malformed: int
    ticket_ids: list[int]
    ai_workflows: list["TicketAiWorkflowResponse"] = Field(
        default_factory=list
    )


class KnowledgeEntry(SQLModel, table=True):
    __tablename__ = "knowledge_entry"

    id: str = Field(primary_key=True)
    title: str
    category: str
    content: str


class SemanticKnowledgeResult(SQLModel):
    rank: int
    kb_id: str
    title: str
    category: str
    similarity: float


class TicketKnowledgeRetrievalResponse(SQLModel):
    ticket_id: int
    results: list[SemanticKnowledgeResult]


class TicketKnowledge(SQLModel, table=True):
    __tablename__ = "ticket_knowledge"

    ticket_id: int = Field(
        foreign_key="ticket.id",
        primary_key=True,
    )

    knowledge_id: str = Field(
        foreign_key="knowledge_entry.id",
        primary_key=True,
    )


class TicketKnowledgeLinkRequest(SQLModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_ids: list[str]


class TicketAiWorkflowStageResult(SQLModel):
    status: Literal["succeeded", "failed", "skipped"]
    detail: str | None = None


class TicketAiWorkflowRetrievalResult(TicketAiWorkflowStageResult):
    knowledge_ids: list[str] = Field(default_factory=list)


class TicketAiWorkflowResponse(SQLModel):
    ticket_id: int
    analysis: TicketAiWorkflowStageResult
    retrieval: TicketAiWorkflowRetrievalResult
    reply: TicketAiWorkflowStageResult
