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
    if draft and (not run or run.ticket_id != ticket_id):
        raise ValueError("Draft retrieval provenance mismatch")
    sources = sources_for_run(session, run.id) if run else []
    return {"mode": "document", "generation_id": str(draft.id) if draft else None,
            "retrieval_run_id": str(run.id) if run else None, "internal_reply": draft.internal_reply if draft else None,
            "sources": [{"id": r.chunk_id, "title": r.document_title, "category": "Other", "content": r.content,
                "source_label": r.source_label, "document_version": r.version, "section_title": r.section,
                "page_start": r.page_start, "page_end": r.page_end, "source_type": r.source_type} for r in sources]}


def document_contexts(session, ticket_ids):
    """Bulk display hydration only; retrieval/ranking/generation stay unchanged.

    Three SELECTs regardless of queue length. Never hydrate 3072-D vectors
    merely to display source text. Preserve the single-ticket latest-draft rule.
    """
    from document_rag_models import KnowledgeChunk, KnowledgeDocument, TicketKnowledgeChunk
    if not ticket_ids:
        return {}
    drafts = session.exec(select(DocumentRagDraft).where(DocumentRagDraft.ticket_id.in_(ticket_ids))
        .order_by(DocumentRagDraft.generated_at.desc(), DocumentRagDraft.id.desc())).all()
    runs = session.exec(select(DocumentRetrievalRun).where(DocumentRetrievalRun.ticket_id.in_(ticket_ids))
        .order_by(DocumentRetrievalRun.retrieved_at.desc(), DocumentRetrievalRun.id.desc())).all()
    latest_draft, latest_run = {}, {}
    for draft in drafts:
        latest_draft.setdefault(draft.ticket_id, draft)
    for run in runs:
        latest_run.setdefault(run.ticket_id, run)
    by_id = {run.id: run for run in runs}
    contexts, owners = {}, {}
    for ticket_id in ticket_ids:
        draft = latest_draft.get(ticket_id)
        run = by_id.get(draft.retrieval_run_id) if draft else latest_run.get(ticket_id)
        if draft and (not run or run.ticket_id != ticket_id):
            raise ValueError("Draft retrieval provenance mismatch")
        contexts[ticket_id] = {"mode": "document", "generation_id": str(draft.id) if draft else None,
            "retrieval_run_id": str(run.id) if run else None,
            "internal_reply": draft.internal_reply if draft else None, "sources": []}
        if run and run.ticket_id == ticket_id:
            owners[run.id] = ticket_id
    if owners:
        rows = session.exec(select(TicketKnowledgeChunk.retrieval_run_id, KnowledgeChunk.id,
            KnowledgeDocument.title, KnowledgeDocument.version, KnowledgeDocument.document_type,
            KnowledgeChunk.section_title, KnowledgeChunk.page_start, KnowledgeChunk.page_end,
            KnowledgeChunk.content, TicketKnowledgeChunk.source_label)
            .join(KnowledgeChunk, KnowledgeChunk.id == TicketKnowledgeChunk.chunk_id)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(TicketKnowledgeChunk.retrieval_run_id.in_(owners))
            .order_by(TicketKnowledgeChunk.rank)).all()
        for run_id, chunk_id, title, version, source_type, section, start, end, content, label in rows:
            contexts[owners[run_id]]["sources"].append({"id": str(chunk_id), "title": title,
                "category": "Other", "content": content, "source_label": label,
                "document_version": version, "section_title": section,
                "page_start": start, "page_end": end, "source_type": source_type})
    return contexts


def reply_from_latest_run(engine, ticket_id):
    detached_ticket(engine, ticket_id)
    with Session(engine) as session:
        run = session.exec(select(DocumentRetrievalRun).where(DocumentRetrievalRun.ticket_id == ticket_id)
                           .order_by(DocumentRetrievalRun.retrieved_at.desc())).first()
        if not run:
            raise ValueError("No persisted document evidence")
        run_id = run.id
    generate_and_save_document_draft(engine=engine, ticket_id=ticket_id, run_id=run_id)
