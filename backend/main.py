from contextlib import asynccontextmanager
import os
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session, select
from database import create_db_and_tables, get_session
from seed_knowledge import seed_knowledge
from services.document_workflow_service import document_context, run_document_workflow, detached_ticket
from models import DocumentSourcePublic


def rag_mode():
    mode = os.getenv("RAG_MODE", "legacy")
    if mode not in {"legacy", "document"}:
        raise ValueError("RAG_MODE must explicitly be legacy or document")
    return mode


def execute_ai_workflow(session, ticket_id):
    if rag_mode() == "document":
        engine = session.get_bind()
        session.rollback()
        return run_document_workflow(engine=engine, ticket_id=ticket_id, analyze=analyze_ticket)
    return run_ticket_ai_workflow(session=session, ticket_id=ticket_id, analyze=analyze_ticket,
        retrieval_service=semantic_retrieval_service, generate_reply=generate_suggested_reply)
from services.llm_service import (
    analyze_ticket,
    generate_suggested_reply,
)
from services.semantic_retrieval_service import (
    EmbeddingServiceError,
    semantic_retrieval_service,
)
from services.pii_redaction_service import PiiRedactionError
from services.email_inbound_service import (
    EmailPersistenceError,
    EmailProviderError,
    create_email_provider_from_environment,
    sync_inbound_email,
)
from services.email_outbound_service import (
    DuplicateEmailDeliveryError,
    EmailOutboundConfigurationError,
    EmailOutboundProviderError,
    EmailSubmissionUncertainError,
    EmailPostSendPersistenceError,
    EmailTicketNotFoundError,
    InboundEmailContextMissingError,
    NonEmailTicketError,
    create_email_outbound_provider_from_environment,
    send_email_reply_and_resolve,
)
from services.ticket_resolution_service import (
    InvalidFinalResponseError,
    TicketAlreadyResolvedError,
    TicketNotFoundError as ResolutionTicketNotFoundError,
    resolve_ticket as resolve_ticket_business,
)
from services.ticket_ai_workflow_service import (
    KnowledgeNotFoundError,
    KnowledgePersistenceError,
    NoLinkedKnowledgeError,
    TicketNotFoundError,
    ResolvedTicketAiConflict,
    analyze_and_persist_ticket,
    generate_and_persist_reply,
    get_persisted_ticket_knowledge,
    link_and_verify_knowledge,
    retrieve_ranked_knowledge,
    run_ticket_ai_workflow,
)
from models import (
    EmailInboundSyncResponse,
    EmailOutboundDelivery,
    EmailOutboundDeliveryPublic,
    EmailSendAndResolveResponse,
    KnowledgeEntry,
    SemanticKnowledgeResult,
    Ticket,
    TicketAiWorkflowResponse,
    TicketCreate,
    TicketKnowledgeRetrievalResponse,
    TicketPublic,
    TicketResolveRequest,
    TicketKnowledgeLinkRequest,
)


DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def get_cors_origins(configured_origins: str | None = None) -> list[str]:
    raw_origins = (
        os.getenv("CORS_ORIGINS", "")
        if configured_origins is None
        else configured_origins
    )
    origins = [
        origin.strip()
        for origin in raw_origins.split(",")
        if origin.strip()
    ]
    if not origins:
        return list(DEFAULT_CORS_ORIGINS)
    if "*" in origins:
        raise ValueError("CORS_ORIGINS must contain explicit origins, not '*'.")
    return origins


@asynccontextmanager
async def lifespan(app: FastAPI):
    mode = rag_mode()
    if mode == "document":
        from database import engine
        if engine.dialect.name != "postgresql":
            raise RuntimeError("Document mode requires PostgreSQL; SQLite fallback is prohibited")
    create_db_and_tables()
    if mode == "legacy":
        seed_knowledge()
    yield


app = FastAPI(
    title="AI Customer Support Ticket Copilot API",
    version="0.1.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "AI Customer Support Ticket Copilot API",
        "rag_mode": rag_mode(),
    }


@app.post(
    "/email/inbound/sync",
    response_model=EmailInboundSyncResponse,
    responses={
        500: {"description": "Inbound Email persistence failed"},
        503: {"description": "Inbound Email provider is unavailable"},
    },
)
def sync_email_inbox(
    session: SessionDep,
    limit: int = Query(default=10, ge=1, le=20),
):
    try:
        provider = create_email_provider_from_environment()
        result = sync_inbound_email(
            session=session,
            provider=provider,
            limit=limit,
        )
    except EmailProviderError as error:
        raise HTTPException(
            status_code=503,
            detail="Inbound Email is temporarily unavailable",
        ) from error
    except EmailPersistenceError as error:
        raise HTTPException(
            status_code=500,
            detail="Inbound Email could not be persisted",
        ) from error

    workflow_results = [
        execute_ai_workflow(session, ticket_id)
        for ticket_id in result.ticket_ids
    ]

    return EmailInboundSyncResponse(
        fetched=result.fetched,
        created=result.created,
        skipped_duplicates=result.skipped_duplicates,
        skipped_malformed=result.skipped_malformed,
        ticket_ids=list(result.ticket_ids),
        ai_workflows=workflow_results,
    )


@app.post("/tickets", response_model=TicketPublic, status_code=201)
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
    if rag_mode() == "document":
        raise HTTPException(status_code=409, detail="Legacy article linking is disabled in document mode")
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    try:
        link_and_verify_knowledge(
            session=session,
            ticket_id=ticket_id,
            knowledge_ids=request.knowledge_ids,
        )
    except KnowledgeNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=f"Knowledge not found: {error.args[0]}",
        ) from error
    except KnowledgePersistenceError as error:
        raise HTTPException(
            status_code=500,
            detail="Knowledge links could not be persisted",
        ) from error
    except ResolvedTicketAiConflict as error:
        raise HTTPException(status_code=409, detail="Resolved Tickets cannot receive new evidence") from error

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

    try:
        return analyze_and_persist_ticket(
            session=session,
            ticket=ticket,
            analyze=analyze_ticket,
        )
    except ResolvedTicketAiConflict as error:
        raise HTTPException(status_code=409, detail="Resolved Tickets cannot be changed by AI") from error
    except PiiRedactionError as error:
        raise HTTPException(
            status_code=503,
            detail="Local privacy protection is temporarily unavailable",
        ) from error

@app.get("/tickets", response_model=list[TicketPublic])
def get_tickets(session: SessionDep):
    tickets = session.exec(select(Ticket)).all()
    deliveries = session.exec(select(EmailOutboundDelivery)).all()
    deliveries_by_ticket = {
        delivery.ticket_id: delivery for delivery in deliveries
    }

    return [
        TicketPublic.model_validate(
            ticket,
            update={
                "email_delivery_submitted": ticket.id in deliveries_by_ticket,
                "document_context": document_context(session, ticket.id) if rag_mode() == "document" else None,
                "email_delivery_submitted_at": (
                    deliveries_by_ticket[ticket.id].submitted_at
                    if ticket.id in deliveries_by_ticket
                    else None
                ),
            },
        )
        for ticket in tickets
    ]

@app.get("/knowledge", response_model=list[KnowledgeEntry])
def get_knowledge(
    session: SessionDep,
    category: str | None = Query(default=None),
):
    if rag_mode() == "document":
        raise HTTPException(status_code=409, detail="Legacy knowledge catalog is disabled in document mode")
    statement = select(KnowledgeEntry)

    if category is not None:
        statement = statement.where(
            KnowledgeEntry.category == category
        )

    return session.exec(statement).all()

@app.get(
    "/tickets/{ticket_id}/knowledge",
    response_model=list[DocumentSourcePublic],
    response_model_exclude_none=True,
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

    if rag_mode() == "document":
        return document_context(session, ticket_id)["sources"]
    return get_persisted_ticket_knowledge(
        session=session,
        ticket_id=ticket_id,
    )


@app.post(
    "/tickets/{ticket_id}/knowledge/retrieve",
    response_model=TicketKnowledgeRetrievalResponse,
    responses={
        404: {"description": "Ticket not found"},
        503: {"description": "Semantic retrieval is temporarily unavailable"},
    },
)
def retrieve_ticket_knowledge(
    ticket_id: int,
    session: SessionDep,
):
    if rag_mode() == "document":
        raise HTTPException(status_code=409, detail="Use document workflow; legacy retrieval is disabled")
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")

    knowledge_entries = session.exec(select(KnowledgeEntry)).all()
    try:
        ranked_knowledge = retrieve_ranked_knowledge(
            ticket=ticket,
            knowledge_entries=knowledge_entries,
            retrieval_service=semantic_retrieval_service,
        )
    except (EmbeddingServiceError, PiiRedactionError) as error:
        raise HTTPException(
            status_code=503,
            detail="Semantic retrieval is temporarily unavailable",
        ) from error

    return TicketKnowledgeRetrievalResponse(
        ticket_id=ticket_id,
        results=[
            SemanticKnowledgeResult(
                rank=rank,
                kb_id=result.knowledge.id,
                title=result.knowledge.title,
                category=result.knowledge.category,
                similarity=result.similarity,
            )
            for rank, result in enumerate(ranked_knowledge, start=1)
        ],
    )


@app.post(
    "/tickets/{ticket_id}/ai-workflow",
    response_model=TicketAiWorkflowResponse,
    responses={404: {"description": "Ticket not found"}},
)
def run_ai_workflow(
    ticket_id: int,
    session: SessionDep,
):
    try:
        return execute_ai_workflow(session, ticket_id)
    except ResolvedTicketAiConflict as error:
        raise HTTPException(status_code=409, detail="Resolved Tickets cannot be changed by AI") from error
    except TicketNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        ) from error


@app.post(
    "/tickets/{ticket_id}/resolve",
    response_model=TicketPublic,
    responses={
        404: {"description": "Ticket not found"},
        409: {"description": "Ticket is already resolved"},
    },
)
def resolve_ticket(
    ticket_id: int,
    request: TicketResolveRequest,
    session: SessionDep,
):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )
    if ticket.channel.lower() == "email":
        raise HTTPException(
            status_code=409,
            detail=(
                "Email Tickets must use the human-approved "
                "send-and-resolve action"
            ),
        )
    try:
        resolved = resolve_ticket_business(
            session=session,
            ticket_id=ticket_id,
            final_response=request.final_response,
            response_origin=request.response_origin,
        )
        return TicketPublic.model_validate(resolved, update={
            "document_context": document_context(session, ticket_id) if rag_mode() == "document" else None,
        })
    except ResolutionTicketNotFoundError as error:
        raise HTTPException(status_code=404, detail="Ticket not found") from error
    except TicketAlreadyResolvedError as error:
        raise HTTPException(
            status_code=409,
            detail="Ticket is already resolved",
        ) from error
    except InvalidFinalResponseError as error:
        raise HTTPException(
            status_code=422,
            detail="Final Response or response origin is invalid",
        ) from error


@app.post(
    "/tickets/{ticket_id}/email/send-and-resolve",
    response_model=EmailSendAndResolveResponse,
    responses={
        404: {"description": "Ticket not found"},
        409: {"description": "Ticket cannot be sent or was already sent"},
        500: {"description": "Post-send persistence could not be confirmed"},
        503: {"description": "Outbound Email provider is unavailable"},
    },
)
def send_email_and_resolve_ticket(
    ticket_id: int,
    request: TicketResolveRequest,
    session: SessionDep,
):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if ticket.channel.lower() != "email":
        raise HTTPException(
            status_code=409,
            detail="This Ticket is not an Email Ticket",
        )
    if ticket.status.lower() == "resolved":
        raise HTTPException(
            status_code=409,
            detail="Ticket is already resolved",
        )

    try:
        provider = create_email_outbound_provider_from_environment()
        result = send_email_reply_and_resolve(
            session=session,
            ticket_id=ticket_id,
            final_response=request.final_response,
            response_origin=request.response_origin,
            provider=provider,
        )
    except EmailTicketNotFoundError as error:
        raise HTTPException(status_code=404, detail="Ticket not found") from error
    except (
        NonEmailTicketError,
        InboundEmailContextMissingError,
        DuplicateEmailDeliveryError,
        TicketAlreadyResolvedError,
    ) as error:
        raise HTTPException(
            status_code=409,
            detail="This Ticket cannot be sent as an outbound Email",
        ) from error
    except InvalidFinalResponseError as error:
        raise HTTPException(
            status_code=422,
            detail="Final Response or response origin is invalid",
        ) from error
    except (
        EmailOutboundConfigurationError,
        EmailOutboundProviderError,
    ) as error:
        raise HTTPException(
            status_code=503,
            detail={"code": "email_not_submitted", "outcome": "rejected", "message": "Email was not submitted or was explicitly rejected."},
        ) from error
    except EmailPostSendPersistenceError as error:
        raise HTTPException(
            status_code=500,
            detail={"code": "email_persistence_uncertain", "outcome": "accepted", "message": "SMTP accepted submission but persistence is uncertain. Verify Sent mail and database state; do not retry automatically."},
        ) from error
    except EmailSubmissionUncertainError as error:
        raise HTTPException(status_code=503, detail={
            "code": "email_submission_uncertain", "outcome": "uncertain",
            "message": "SMTP acceptance is uncertain. Verify Sent mail before retrying; do not retry automatically."
        }) from error

    delivery = result.delivery
    if delivery.id is None:
        raise HTTPException(
            status_code=500,
            detail="Outbound Email persistence could not be confirmed",
        )
    return EmailSendAndResolveResponse(
        ticket=TicketPublic.model_validate(
            result.ticket,
            update={
                "email_delivery_submitted": True,
                "email_delivery_submitted_at": delivery.submitted_at,
                "document_context": document_context(session, ticket_id) if rag_mode() == "document" else None,
            },
        ),
        delivery=EmailOutboundDeliveryPublic.model_validate(delivery),
    )


@app.post("/tickets/{ticket_id}/ai-reply", response_model=TicketPublic)
def run_ai_reply(
    ticket_id: int,
    session: SessionDep,
):
    if rag_mode() == "document":
        from services.document_workflow_service import reply_from_latest_run
        engine = session.get_bind()
        session.rollback()
        try:
            reply_from_latest_run(engine, ticket_id)
            return TicketPublic.model_validate(session.get(Ticket, ticket_id), update={
                "document_context": document_context(session, ticket_id),
            })
        except TicketNotFoundError:
            raise HTTPException(status_code=404, detail="Ticket not found") from None
        except ResolvedTicketAiConflict:
            raise HTTPException(status_code=409, detail="Resolved Tickets cannot be changed by AI") from None
        except Exception:
            raise HTTPException(status_code=503, detail="Document reply unavailable; manual response remains available") from None
    # 1. 讀取 Ticket
    ticket = session.get(Ticket, ticket_id)

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found",
        )

    knowledge_entries = get_persisted_ticket_knowledge(
        session=session,
        ticket_id=ticket_id,
    )

    try:
        return generate_and_persist_reply(
            session=session,
            ticket=ticket,
            knowledge_entries=knowledge_entries,
            generate_reply=generate_suggested_reply,
        )
    except ResolvedTicketAiConflict as error:
        raise HTTPException(status_code=409, detail="Resolved Tickets cannot be changed by AI") from error
    except NoLinkedKnowledgeError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error
    except PiiRedactionError as error:
        raise HTTPException(
            status_code=503,
            detail="Local privacy protection is temporarily unavailable",
        ) from error
