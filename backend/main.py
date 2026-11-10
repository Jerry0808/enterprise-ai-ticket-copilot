from contextlib import asynccontextmanager
import json
import os
from typing import Annotated

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query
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
        return run_document_workflow(engine=engine, ticket_id=ticket_id)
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
from services.operation_logging import logger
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
    TicketAiWorkflowStageResult,
    TicketAiWorkflowRetrievalResult,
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
    from services.demo_access_service import validate_cloud_settings, demo_email
    validate_cloud_settings()
    mode = rag_mode()
    if mode == "document":
        from database import engine
        if engine.dialect.name != "postgresql":
            raise RuntimeError("Document mode requires PostgreSQL; SQLite fallback is prohibited")
    create_db_and_tables()
    if mode == "legacy":
        seed_knowledge()
    if demo_email():
        from sqlalchemy import inspect
        from database import engine
        from quality_models import QUALITY_TABLES
        if not {t.name for t in QUALITY_TABLES}.issubset(inspect(engine).get_table_names()):
            raise RuntimeError("Run the explicit additive quality migration before enabling quality/demo mode")
    yield


app = FastAPI(
    title="AI Customer Support Ticket Copilot API",
    version="0.1.0",
    lifespan=lifespan,
)


SessionDep = Annotated[Session, Depends(get_session)]

from draft_tools_api import router as quality_router
from services.demo_access_service import require_demo_access
app.include_router(quality_router)
from support_api import router as support_router
app.include_router(support_router)
from demo_session_api import router as demo_session_router
app.include_router(demo_session_router)
app.middleware("http")(require_demo_access)
# Outermost CORS must also cover rejected authentication responses, otherwise
# the allowed frontend sees a network error instead of an ordinary 401.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check(session: SessionDep):
    from sqlalchemy.exc import SQLAlchemyError
    from services.demo_access_service import demo_email, access_required, local_no_auth
    try:
        session.exec(select(1)).one()
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    return {
        "status": "ok",
        "service": "AI Customer Support Ticket Copilot API",
        "rag_mode": rag_mode(),
        "database_ready": True,
        "email_mode": "demo" if demo_email() else "live",
        "quality_enabled": False,
        "access_required": access_required(),
        "local_no_auth": local_no_auth(),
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
    from services.demo_access_service import demo_email
    if demo_email():
        raise HTTPException(409, "Email ingestion disabled in demo mode")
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

    workflow_results = []
    for ticket_id in result.ticket_ids:
        try:
            workflow_results.append(execute_ai_workflow(session, ticket_id))
        except Exception as error:
            # Ingestion already committed each Ticket. Discard only pending AI
            # work, and do not misreport a saved case as an ingestion failure.
            session.rollback()
            logger.warning(json.dumps({
                "stage": "post_ingestion_ai", "ticket_id": ticket_id,
                "status": "failed", "exception_class": type(error).__name__,
            }))
            workflow_results.append(TicketAiWorkflowResponse(
                ticket_id=ticket_id,
                analysis=TicketAiWorkflowStageResult(status="skipped", detail="AI workflow interrupted; case remains saved"),
                retrieval=TicketAiWorkflowRetrievalResult(status="failed", detail="Workflow completion could not be confirmed"),
                reply=TicketAiWorkflowStageResult(status="failed", detail="AI draft unavailable; manual handling remains possible"),
            ))

    return EmailInboundSyncResponse(
        fetched=result.fetched,
        created=result.created,
        skipped_duplicates=result.skipped_duplicates,
        skipped_malformed=result.skipped_malformed,
        ticket_ids=list(result.ticket_ids),
        ai_workflows=workflow_results,
    )


@app.post("/tickets", response_model=TicketPublic, status_code=201)
def create_ticket(ticket: TicketCreate, session: SessionDep, background_tasks: BackgroundTasks):
    from services.ticket_creation_service import persist_ticket
    from services.draft_task_service import enqueue, status
    saved = persist_ticket(session, ticket)
    enqueue(background_tasks, session.get_bind(), saved.id)
    return TicketPublic.model_validate(saved, update={"ai_draft_status": status(session.get_bind(), saved)})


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
    from services.demo_access_service import demo_email
    from quality_models import DemoSubmission
    simulated = {s.ticket_id for s in session.exec(select(DemoSubmission)).all()} if demo_email() else set()
    from services.draft_task_service import status
    from services.document_workflow_service import document_contexts
    contexts = document_contexts(session, [t.id for t in tickets]) if rag_mode() == "document" else {}

    return [
        TicketPublic.model_validate(
            ticket,
            update={
                "email_delivery_submitted": ticket.id in deliveries_by_ticket,
                "demo_submission": ticket.id in simulated,
                "document_context": contexts.get(ticket.id),
                "ai_draft_status": status(session.get_bind(), ticket),
                "email_delivery_submitted_at": (
                    deliveries_by_ticket[ticket.id].submitted_at
                    if ticket.id in deliveries_by_ticket
                    else None
                ),
            },
        )
        for ticket in tickets
    ]


@app.get("/tickets/{ticket_id}", response_model=TicketPublic)
def get_ticket(ticket_id: int, session: SessionDep):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    from services.draft_task_service import status
    from services.demo_access_service import demo_email
    from quality_models import DemoSubmission
    delivery = session.exec(select(EmailOutboundDelivery).where(EmailOutboundDelivery.ticket_id == ticket_id)).first()
    simulated = demo_email() and session.exec(select(DemoSubmission).where(DemoSubmission.ticket_id == ticket_id)).first() is not None
    return TicketPublic.model_validate(ticket, update={
        "document_context": document_context(session, ticket_id) if rag_mode() == "document" else None,
        "ai_draft_status": status(session.get_bind(), ticket),
        "demo_submission": simulated,
        "email_delivery_submitted": delivery is not None,
        "email_delivery_submitted_at": delivery.submitted_at if delivery else None,
    })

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
    from services.draft_task_service import enabled, retry
    if enabled():
        ticket = session.get(Ticket, ticket_id)
        if not ticket:
            raise HTTPException(404, "Ticket not found")
        if ticket.status.lower() == "resolved" or ticket.ai_suggested_reply.strip():
            raise HTTPException(409, "Draft already saved or ticket resolved")
        engine = session.get_bind()
        session.rollback()
        result = retry(engine, ticket_id)
        if result is None:
            raise HTTPException(503, "Draft outcome unconfirmed; reload before retrying")
        return result
    from services.demo_access_service import cloud_demo
    if cloud_demo():
        if os.getenv("DEMO_ALLOW_AI", "false").lower() != "true":
            raise HTTPException(409, "Live AI disabled until the owner authorizes controlled calls")
        from services.quality_task_service import reserve_budget
        if not reserve_budget(session, "generation", int(os.getenv("AI_GENERATION_DAILY_LIMIT", "10"))):
            session.rollback()
            raise HTTPException(429, "Demo daily AI request limit reached")
        session.commit()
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
    from services.demo_access_service import demo_email
    if demo_email():
        raise HTTPException(409, "Live SMTP disabled; use explicit demo-send action")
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
