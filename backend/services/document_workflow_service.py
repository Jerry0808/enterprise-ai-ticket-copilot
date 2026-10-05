"""Document-mode orchestration with partial progress and manual fallback."""
from sqlmodel import Session, select

from document_rag_models import DocumentRagDraft, DocumentRetrievalRun
from models import Ticket, TicketAiWorkflowResponse, TicketAiWorkflowRetrievalResult, TicketAiWorkflowStageResult
from services.document_retrieval_service import retrieve_document_chunks, persist_retrieval, sources_for_run
from services.document_reply_service import generate_and_save_document_draft
from services.operation_logging import observe_operation
from services.ticket_ai_workflow_service import TicketNotFoundError, ResolvedTicketAiConflict


@observe_operation("ai_analysis")
def document_analysis(*, ticket, analyze, protected):
    return analyze(protected.redacted_subject, protected.redacted_description)


def detached_ticket(engine, ticket_id):
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if not ticket:
            raise TicketNotFoundError(ticket_id)
        if ticket.status.lower() == "resolved":
            raise ResolvedTicketAiConflict("Resolved ticket cannot be changed by AI")
        session.expunge(ticket)
    return ticket


@observe_operation("ai_workflow")
def run_document_workflow(*, engine, ticket_id, analyze=None):
    from services.ticket_ai_workflow_service import redact_ticket_for_external_ai
    ticket = detached_ticket(engine, ticket_id)
    analysis = TicketAiWorkflowStageResult(status="skipped", detail="Optional case insights are not required for document drafts")
    retrieval = TicketAiWorkflowRetrievalResult(status="failed", detail="Document retrieval unavailable; no legacy fallback")
    reply = TicketAiWorkflowStageResult(status="skipped", detail="Reply requires persisted document evidence")
    # Analysis is opt-in for explicit callers, never an automatic demo dependency.
    if analyze is not None:
        analysis = TicketAiWorkflowStageResult(status="failed", detail="Optional case insights unavailable")
        try:
            protected = redact_ticket_for_external_ai(ticket=ticket)
            result = document_analysis(ticket=ticket, analyze=analyze, protected=protected)
            with Session(engine) as session, session.begin():
                current = session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).one()
                if current.status.lower() == "resolved":
                    raise ResolvedTicketAiConflict("Ticket closed during analysis")
                current.ai_summary, current.category, current.priority = result.summary, result.category, result.priority.lower()
                session.add(current)
            analysis = TicketAiWorkflowStageResult(status="succeeded")
        except ResolvedTicketAiConflict:
            raise
        except Exception:
            pass  # Explicit failed stage; persisted ticket remains usable manually.
    try:
        batch = retrieve_document_chunks(engine=engine, ticket=detached_ticket(engine, ticket_id))
        run_id = persist_retrieval(engine, ticket_id, batch.results, batch.corpus_fingerprint, batch.query_input_hash)
        retrieval = TicketAiWorkflowRetrievalResult(status="succeeded", knowledge_ids=[r.chunk_id for r in batch.results])
    except ResolvedTicketAiConflict:
        raise
    except Exception:
        return TicketAiWorkflowResponse(ticket_id=ticket_id, analysis=analysis, retrieval=retrieval, reply=reply)
    try:
        generate_and_save_document_draft(engine=engine, ticket_id=ticket_id, run_id=run_id)
        reply = TicketAiWorkflowStageResult(status="succeeded")
    except ResolvedTicketAiConflict:
        raise
    except Exception:
        reply = TicketAiWorkflowStageResult(status="failed", detail="Document draft unavailable; evidence retained; manual reply remains available")
    return TicketAiWorkflowResponse(ticket_id=ticket_id, analysis=analysis, retrieval=retrieval, reply=reply)


def document_context(session, ticket_id):
    # Sources track the displayed AI generation, never a later unrelated run.
    draft = session.exec(select(DocumentRagDraft).where(DocumentRagDraft.ticket_id == ticket_id)
                         .order_by(DocumentRagDraft.generated_at.desc(), DocumentRagDraft.id.desc())).first()
    run = session.get(DocumentRetrievalRun, draft.retrieval_run_id) if draft else session.exec(
        select(DocumentRetrievalRun).where(DocumentRetrievalRun.ticket_id == ticket_id)
        .order_by(DocumentRetrievalRun.retrieved_at.desc(), DocumentRetrievalRun.id.desc())).first()
    sources = sources_for_run(session, run.id) if run else []
    return {"mode": "document", "generation_id": str(draft.id) if draft else None,
            "retrieval_run_id": str(run.id) if run else None, "internal_reply": draft.internal_reply if draft else None,
            "sources": [{"id": r.chunk_id, "title": r.document_title, "category": "Other", "content": r.content,
                "source_label": r.source_label, "document_version": r.version, "section_title": r.section,
                "page_start": r.page_start, "page_end": r.page_end, "source_type": r.source_type} for r in sources]}


def reply_from_latest_run(engine, ticket_id):
    detached_ticket(engine, ticket_id)
    with Session(engine) as session:
        run = session.exec(select(DocumentRetrievalRun).where(DocumentRetrievalRun.ticket_id == ticket_id)
                           .order_by(DocumentRetrievalRun.retrieved_at.desc())).first()
        if not run:
            raise ValueError("No persisted document evidence")
        run_id = run.id
    generate_and_save_document_draft(engine=engine, ticket_id=ticket_id, run_id=run_id)
