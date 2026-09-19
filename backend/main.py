from contextlib import asynccontextmanager
from typing import Annotated
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session, select
from database import create_db_and_tables, get_session
from seed_knowledge import seed_knowledge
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