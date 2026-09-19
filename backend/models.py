from datetime import datetime, timezone

from sqlmodel import SQLModel, Field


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


class TicketCreate(TicketBase):
    pass

class TicketUpdate(SQLModel):
    status: str | None = None
    final_response: str | None = None
    was_human_edited: bool | None = None
    used_ai_suggestion: bool | None = None

class TicketPublic(TicketBase):
    id: int
    created_at: datetime
class KnowledgeEntry(SQLModel, table=True):
    __tablename__ = "knowledge_entry"

    id: str = Field(primary_key=True)
    title: str
    category: str
    content: str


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
    knowledge_ids: list[str]