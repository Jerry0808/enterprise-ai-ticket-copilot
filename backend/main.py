from contextlib import asynccontextmanager
from typing import Annotated
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session, select
from database import create_db_and_tables, get_session
from seed_knowledge import seed_knowledge
from services.llm_service import (
    analyze_ticket,
    generate_suggested_reply,
)
from models import (
    KnowledgeEntry,
    Ticket,
    TicketCreate,
    TicketPublic,
    TicketUpdate,
    TicketKnowledge,
    TicketKnowledgeLinkRequest,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    seed_knowledge()
    yield


app = FastAPI(
    title="Relay API",
    version="0.1.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "Relay API",
    }


@app.post("/tickets", response_model=TicketPublic)
def create_ticket(ticket: TicketCreate, session: SessionDep):
    db_ticket = Ticket.model_validate(ticket)

    session.add(db_ticket)
    session.commit()
    session.refresh(db_ticket)

    return db_ticket

@app.post("/tickets/{ticket_id}/knowledge")
def link_ticket_knowledge(
    ticket_id: int,
    request: TicketKnowledgeLinkRequest,
    session: SessionDep,
):
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    for knowledge_id in request.knowledge_ids:
        knowledge = session.get(
            KnowledgeEntry,
            knowledge_id,
        )

        if not knowledge:
            raise HTTPException(
                status_code=404,
                detail=f"Knowledge not found: {knowledge_id}",
            )

        statement = select(TicketKnowledge).where(
            TicketKnowledge.ticket_id == ticket_id,
            TicketKnowledge.knowledge_id == knowledge_id,
        )

        existing = session.exec(statement).first()

        if not existing:
            link = TicketKnowledge(
                ticket_id=ticket_id,
                knowledge_id=knowledge_id,
            )

            session.add(link)

    session.commit()

    return {
        "ticket_id": ticket_id,
        "knowledge_ids": request.knowledge_ids,
    }

@app.post("/tickets/{ticket_id}/ai-analysis", response_model=TicketPublic)
def run_ai_analysis(
    ticket_id: int,
    session: Session = Depends(get_session),
):
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    analysis = analyze_ticket(
        subject=ticket.subject,
        description=ticket.description,
    )

    ticket.ai_summary = analysis.summary
    ticket.category = analysis.category

    # Backend目前 priority 儲存為 lowercase
    ticket.priority = analysis.priority.lower()

    session.add(ticket)
    session.commit()
    session.refresh(ticket)

    return ticket

@app.get("/tickets", response_model=list[TicketPublic])
def get_tickets(session: SessionDep):
    tickets = session.exec(select(Ticket)).all()

    return tickets

@app.get("/knowledge", response_model=list[KnowledgeEntry])
def get_knowledge(
    session: SessionDep,
    category: str | None = Query(default=None),
):
    statement = select(KnowledgeEntry)

    if category is not None:
        statement = statement.where(
            KnowledgeEntry.category == category
        )

    return session.exec(statement).all()

@app.get(
    "/tickets/{ticket_id}/knowledge",
    response_model=list[KnowledgeEntry],
)
def get_ticket_knowledge(
    ticket_id: int,
    session: SessionDep,
):
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    statement = (
        select(KnowledgeEntry)
        .join(
            TicketKnowledge,
            TicketKnowledge.knowledge_id == KnowledgeEntry.id,
        )
        .where(
            TicketKnowledge.ticket_id == ticket_id
        )
    )

    knowledge = session.exec(statement).all()

    return knowledge

@app.patch("/tickets/{ticket_id}", response_model=TicketPublic)
def update_ticket(
    ticket_id: int,
    ticket_update: TicketUpdate,
    session: SessionDep,
):
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    update_data = ticket_update.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(ticket, field, value)

    session.add(ticket)
    session.commit()
    session.refresh(ticket)

    return ticket
@app.post("/tickets/{ticket_id}/ai-reply", response_model=TicketPublic)
def run_ai_reply(
    ticket_id: int,
    session: SessionDep,
):
    # 1. 讀取 Ticket
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    # 2. 讀取這張 Ticket 已經連結的 Knowledge
    statement = (
        select(KnowledgeEntry)
        .join(
            TicketKnowledge,
            TicketKnowledge.knowledge_id == KnowledgeEntry.id,
        )
        .where(
            TicketKnowledge.ticket_id == ticket_id
        )
    )

    knowledge_entries = session.exec(statement).all()

    # 3. Grounded Reply 不應該在沒有 Knowledge 時亂生成
    if not knowledge_entries:
        raise HTTPException(
            status_code=400,
            detail="No linked knowledge found for this ticket",
        )

    # 4. Ticket + Analysis + Knowledge → Gemini
    suggested_reply = generate_suggested_reply(
        subject=ticket.subject,
        description=ticket.description,
        summary=ticket.ai_summary,
        category=ticket.category,
        priority=ticket.priority.title(),
        knowledge_entries=[
            {
                "id": knowledge.id,
                "title": knowledge.title,
                "content": knowledge.content,
            }
            for knowledge in knowledge_entries
        ],
    )

    # 5. 寫回 SQLite
    ticket.ai_suggested_reply = suggested_reply

    session.add(ticket)
    session.commit()
    session.refresh(ticket)

    return ticket