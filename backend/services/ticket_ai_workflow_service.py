from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlalchemy import func, update
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from models import (
    KnowledgeEntry,
    Ticket,
    TicketAiWorkflowResponse,
    TicketAiWorkflowRetrievalResult,
    TicketAiWorkflowStageResult,
    TicketKnowledge,
)
from services.llm_service import TicketAnalysis
from services.operation_logging import observe_operation
from services.pii_redaction_service import (
    PiiRedactionError,
    PiiRedactionService,
    TicketTextRedaction,
    pii_redaction_service,
)
from services.semantic_retrieval_service import (
    EmbeddingServiceError,
    RankedKnowledge,
    SemanticRetrievalService,
)


class TicketNotFoundError(LookupError):
    """Raised when a workflow is requested for a missing Ticket."""


class ResolvedTicketAiConflict(RuntimeError):
    """AI cannot mutate a resolved ticket; reopening is not supported."""


def require_open_ai_ticket(session: Session, ticket_id: int) -> None:
    status = session.exec(select(Ticket.status).where(Ticket.id == ticket_id)).one_or_none()
    if status is None:
        raise TicketNotFoundError(ticket_id)
    if status.lower() == "resolved":
        raise ResolvedTicketAiConflict("Resolved Tickets cannot be changed by AI.")


def persist_ai_fields(session: Session, ticket: Ticket, **values: str) -> Ticket:
    # Conditional UPDATE makes the check and write atomic. Only this short
    # transaction takes a row lock, never the external generation call.
    result = session.execute(update(Ticket).where(
        Ticket.id == ticket.id, func.lower(Ticket.status) != "resolved"
    ).values(**values).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        session.rollback()
        raise ResolvedTicketAiConflict("Ticket closed before AI results could be saved.")
    session.commit()
    session.refresh(ticket)
    return ticket


class KnowledgeNotFoundError(LookupError):
    """Raised when a requested Knowledge article no longer exists."""


class KnowledgePersistenceError(RuntimeError):
    """Raised when retrieved Knowledge cannot be verified as persisted."""


class NoLinkedKnowledgeError(RuntimeError):
    """Raised when grounded generation has no persisted evidence."""


AnalysisFunction = Callable[[str, str], TicketAnalysis]
ReplyFunction = Callable[..., str]


@observe_operation("pii_guard")
def redact_ticket_for_external_ai(
    *,
    ticket: Ticket,
    pii_service: PiiRedactionService | None = None,
) -> TicketTextRedaction:
    service = pii_service or pii_redaction_service
    return service.redact_ticket_text(
        subject=ticket.subject,
        description=ticket.description,
        summary=ticket.ai_summary,
    )


@observe_operation("ai_analysis")
def analyze_and_persist_ticket(
    *,
    session: Session,
    ticket: Ticket,
    analyze: AnalysisFunction,
    redaction: TicketTextRedaction | None = None,
    pii_service: PiiRedactionService | None = None,
) -> Ticket:
    require_open_ai_ticket(session, ticket.id)
    protected_input = redaction or redact_ticket_for_external_ai(
        ticket=ticket,
        pii_service=pii_service,
    )
    analysis = analyze(
        protected_input.redacted_subject,
        protected_input.redacted_description,
    )
    return persist_ai_fields(session, ticket, ai_summary=analysis.summary,
                             category=analysis.category, priority=analysis.priority.lower())


@observe_operation("retrieval")
def retrieve_ranked_knowledge(
    *,
    ticket: Ticket,
    knowledge_entries: Sequence[KnowledgeEntry],
    retrieval_service: SemanticRetrievalService,
    redaction: TicketTextRedaction | None = None,
    pii_service: PiiRedactionService | None = None,
) -> list[RankedKnowledge]:
    protected_input = redaction or redact_ticket_for_external_ai(
        ticket=ticket,
        pii_service=pii_service,
    )
    return retrieval_service.retrieve(
        subject=protected_input.redacted_subject,
        description=protected_input.redacted_description,
        knowledge_entries=knowledge_entries,
    )


def get_persisted_ticket_knowledge(
    *,
    session: Session,
    ticket_id: int,
) -> list[KnowledgeEntry]:
    statement = (
        select(KnowledgeEntry)
        .join(
            TicketKnowledge,
            TicketKnowledge.knowledge_id == KnowledgeEntry.id,
        )
        .where(TicketKnowledge.ticket_id == ticket_id)
    )
    return list(session.exec(statement).all())


@observe_operation("knowledge_linking")
def link_and_verify_knowledge(
    *,
    session: Session,
    ticket_id: int,
    knowledge_ids: Sequence[str],
) -> list[KnowledgeEntry]:
    requested_ids = list(dict.fromkeys(knowledge_ids))
    # Knowledge links written by the AI workflow must not change after closure.
    # This lock is acquired only after retrieval and released by commit below.
    status = session.exec(select(Ticket.status).where(Ticket.id == ticket_id).with_for_update()).one_or_none()
    if status is None:
        raise TicketNotFoundError(ticket_id)
    if status.lower() == "resolved":
        session.rollback()
        raise ResolvedTicketAiConflict("Resolved Tickets cannot receive new AI evidence.")
    if not requested_ids:
        session.rollback()
        return []

    existing_knowledge = {
        entry.id: entry
        for entry in session.exec(
            select(KnowledgeEntry).where(
                KnowledgeEntry.id.in_(requested_ids)
            )
        ).all()
    }
    missing_knowledge = [
        knowledge_id
        for knowledge_id in requested_ids
        if knowledge_id not in existing_knowledge
    ]
    if missing_knowledge:
        raise KnowledgeNotFoundError(missing_knowledge[0])

    existing_links = {
        link.knowledge_id
        for link in session.exec(
            select(TicketKnowledge).where(
                TicketKnowledge.ticket_id == ticket_id,
                TicketKnowledge.knowledge_id.in_(requested_ids),
            )
        ).all()
    }
    for knowledge_id in requested_ids:
        if knowledge_id not in existing_links:
            session.add(
                TicketKnowledge(
                    ticket_id=ticket_id,
                    knowledge_id=knowledge_id,
                )
            )

    commit_error: SQLAlchemyError | None = None
    try:
        session.commit()
    except SQLAlchemyError as error:
        # A concurrent rerun may have inserted the same primary-key links.
        # Roll back this transaction, then trust only a fresh persistence check.
        session.rollback()
        commit_error = error

    persisted = {
        entry.id: entry
        for entry in get_persisted_ticket_knowledge(
            session=session,
            ticket_id=ticket_id,
        )
        if entry.id in requested_ids
    }
    missing_links = [
        knowledge_id
        for knowledge_id in requested_ids
        if knowledge_id not in persisted
    ]
    if missing_links:
        raise KnowledgePersistenceError(
            "Retrieved Knowledge links could not be verified."
        ) from commit_error

    return [persisted[knowledge_id] for knowledge_id in requested_ids]


@observe_operation("grounded_reply")
def generate_and_persist_reply(
    *,
    session: Session,
    ticket: Ticket,
    knowledge_entries: Sequence[KnowledgeEntry],
    generate_reply: ReplyFunction,
    redaction: TicketTextRedaction | None = None,
    pii_service: PiiRedactionService | None = None,
) -> Ticket:
    require_open_ai_ticket(session, ticket.id)
    if not knowledge_entries:
        raise NoLinkedKnowledgeError(
            "No linked knowledge found for this ticket"
        )

    protected_input = redaction or redact_ticket_for_external_ai(
        ticket=ticket,
        pii_service=pii_service,
    )
    redacted_reply = generate_reply(
        subject=protected_input.redacted_subject,
        description=protected_input.redacted_description,
        summary=protected_input.redacted_summary,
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
    return persist_ai_fields(session, ticket,
                             ai_suggested_reply=protected_input.rehydrate_safe(redacted_reply))


@observe_operation("ai_workflow")
def run_ticket_ai_workflow(
    *,
    session: Session,
    ticket_id: int,
    analyze: AnalysisFunction,
    retrieval_service: SemanticRetrievalService,
    generate_reply: ReplyFunction,
    pii_service: PiiRedactionService | None = None,
) -> TicketAiWorkflowResponse:
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise TicketNotFoundError(ticket_id)
    require_open_ai_ticket(session, ticket_id)

    try:
        protected_input = redact_ticket_for_external_ai(
            ticket=ticket,
            pii_service=pii_service,
        )
    except PiiRedactionError:
        return TicketAiWorkflowResponse(
            ticket_id=ticket_id,
            analysis=TicketAiWorkflowStageResult(
                status="failed",
                detail="Local privacy protection is temporarily unavailable",
            ),
            retrieval=TicketAiWorkflowRetrievalResult(
                status="failed",
                detail="Semantic retrieval was blocked by privacy protection",
            ),
            reply=TicketAiWorkflowStageResult(
                status="skipped",
                detail="Grounded reply was blocked by privacy protection",
            ),
        )

    try:
        analyze_and_persist_ticket(
            session=session,
            ticket=ticket,
            analyze=analyze,
            redaction=protected_input,
        )
        analysis_result = TicketAiWorkflowStageResult(status="succeeded")
    except ResolvedTicketAiConflict:
        raise
    except Exception:
        session.rollback()
        ticket = session.get(Ticket, ticket_id)
        analysis_result = TicketAiWorkflowStageResult(
            status="failed",
            detail="AI analysis is temporarily unavailable",
        )

    knowledge_entries = list(session.exec(select(KnowledgeEntry)).all())
    try:
        ranked_knowledge = retrieve_ranked_knowledge(
            ticket=ticket,
            knowledge_entries=knowledge_entries,
            retrieval_service=retrieval_service,
            redaction=protected_input,
        )
    except EmbeddingServiceError:
        return TicketAiWorkflowResponse(
            ticket_id=ticket_id,
            analysis=analysis_result,
            retrieval=TicketAiWorkflowRetrievalResult(
                status="failed",
                detail="Semantic retrieval is temporarily unavailable",
            ),
            reply=TicketAiWorkflowStageResult(
                status="skipped",
                detail="Grounded reply requires persisted Knowledge",
            ),
        )

    retrieved_ids = [result.knowledge.id for result in ranked_knowledge]
    if not retrieved_ids:
        return TicketAiWorkflowResponse(
            ticket_id=ticket_id,
            analysis=analysis_result,
            retrieval=TicketAiWorkflowRetrievalResult(
                status="succeeded",
                detail="No relevant Knowledge was available",
            ),
            reply=TicketAiWorkflowStageResult(
                status="skipped",
                detail="Grounded reply requires persisted Knowledge",
            ),
        )

    try:
        persisted_knowledge = link_and_verify_knowledge(
            session=session,
            ticket_id=ticket_id,
            knowledge_ids=retrieved_ids,
        )
    except (KnowledgeNotFoundError, KnowledgePersistenceError):
        session.rollback()
        actually_linked = {
            entry.id
            for entry in get_persisted_ticket_knowledge(
                session=session,
                ticket_id=ticket_id,
            )
        }
        return TicketAiWorkflowResponse(
            ticket_id=ticket_id,
            analysis=analysis_result,
            retrieval=TicketAiWorkflowRetrievalResult(
                status="failed",
                detail="Retrieved Knowledge could not be fully persisted",
                knowledge_ids=[
                    knowledge_id
                    for knowledge_id in retrieved_ids
                    if knowledge_id in actually_linked
                ],
            ),
            reply=TicketAiWorkflowStageResult(
                status="skipped",
                detail="Grounded reply requires verified persisted Knowledge",
            ),
        )

    retrieval_result = TicketAiWorkflowRetrievalResult(
        status="succeeded",
        knowledge_ids=[entry.id for entry in persisted_knowledge],
    )
    ticket = session.get(Ticket, ticket_id)
    try:
        protected_reply_input = redact_ticket_for_external_ai(
            ticket=ticket,
            pii_service=pii_service,
        )
        generate_and_persist_reply(
            session=session,
            ticket=ticket,
            knowledge_entries=persisted_knowledge,
            generate_reply=generate_reply,
            redaction=protected_reply_input,
        )
        reply_result = TicketAiWorkflowStageResult(status="succeeded")
    except PiiRedactionError:
        session.rollback()
        reply_result = TicketAiWorkflowStageResult(
            status="failed",
            detail="Grounded reply was blocked by privacy protection",
        )
    except ResolvedTicketAiConflict:
        raise
    except Exception:
        session.rollback()
        reply_result = TicketAiWorkflowStageResult(
            status="failed",
            detail="AI suggested reply is temporarily unavailable",
        )

    return TicketAiWorkflowResponse(
        ticket_id=ticket_id,
        analysis=analysis_result,
        retrieval=retrieval_result,
        reply=reply_result,
    )
