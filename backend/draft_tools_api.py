"""Formal Demo routes: deterministic reminders and simulated human submission only.

Historical evaluators remain in quality_api for isolated research, never mounted here.
"""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from sqlalchemy.exc import IntegrityError
from database import get_session
from document_rag_models import DocumentRagDraft, DocumentRetrievalRun, utc_now
from models import Ticket, TicketPublic, TicketResolveRequest
from quality_models import QualityEvaluation, DemoSubmission
from services.document_retrieval_service import sources_for_run
from services.document_workflow_service import document_context
from services.draft_rules_service import RULE_VERSION, rule_issues
from services.demo_access_service import demo_email
from services.ticket_resolution_service import apply_ticket_resolution, InvalidFinalResponseError, TicketAlreadyResolvedError

router = APIRouter()


def checked_draft(session, ticket_id, draft_id):
    draft = session.get(DocumentRagDraft, draft_id)
    run = session.get(DocumentRetrievalRun, draft.retrieval_run_id) if draft else None
    if not draft or draft.ticket_id != ticket_id or not run or run.ticket_id != ticket_id:
        raise HTTPException(404, "Draft not found")
    return draft


def check_response(task):
    # Only expose deterministic results. Never resurrect a historical AI judgment.
    if task and (task.status != "completed" or not task.result or task.result.get("semantic_status") != "disabled"):
        return {"semantic_enabled": False, "evaluation": None}
    return {"semantic_enabled": False, "evaluation": None if not task else {
        "id": task.id, "draft_id": task.draft_id, "retrieval_run_id": task.retrieval_run_id,
        "status": "completed", "error_type": None, "evaluator_model": None, "result": task.result}}


def existing_check(session, draft_id):
    return session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
        QualityEvaluation.rule_version == RULE_VERSION)).first()


@router.get("/tickets/{ticket_id}/drafts/{draft_id}/quality-check")
def get_check(ticket_id: int, draft_id: UUID, session: Session = Depends(get_session)):
    checked_draft(session, ticket_id, draft_id)
    return check_response(existing_check(session, draft_id))


@router.post("/tickets/{ticket_id}/drafts/{draft_id}/quality-check")
def run_check(ticket_id: int, draft_id: UUID, session: Session = Depends(get_session)):
    if not session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).first():
        raise HTTPException(404, "Ticket not found")
    draft = checked_draft(session, ticket_id, draft_id)
    previous = existing_check(session, draft_id)
    if previous:
        if check_response(previous)["evaluation"] is None:
            raise HTTPException(409, "Historical semantic check retained; cannot overwrite")
        return check_response(previous)
    sources = sources_for_run(session, draft.retrieval_run_id)
    task = QualityEvaluation(ticket_id=ticket_id, draft_id=draft.id, retrieval_run_id=draft.retrieval_run_id,
        generation_model=draft.model, rule_version=RULE_VERSION, status="completed", attempts=0,
        finished_at=utc_now(), result={"kind": RULE_VERSION, "semantic_status": "disabled",
            "rule_issues": rule_issues(draft.internal_reply, {s.source_label for s in sources}),
            "semantic_issues": [], "sources": []})
    session.add(task)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        winner = existing_check(session, draft_id)
        if not winner or check_response(winner)["evaluation"] is None:
            raise HTTPException(409, "Check result conflict") from None
        return check_response(winner)
    session.refresh(task)
    return check_response(task)


@router.get("/demo/config")
def demo_config():
    return {"email_mode": "demo" if demo_email() else "live", "quality_enabled": False}


@router.post("/tickets/{ticket_id}/demo-send", response_model=TicketPublic)
def simulate_send(ticket_id: int, request: TicketResolveRequest, session: Session = Depends(get_session)):
    if not demo_email():
        raise HTTPException(409, "Simulated send requires EMAIL_MODE=demo")
    ticket = session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).first()
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    try:
        apply_ticket_resolution(ticket=ticket, final_response=request.final_response, response_origin=request.response_origin)
    except TicketAlreadyResolvedError:
        raise HTTPException(409, "Ticket already resolved") from None
    except InvalidFinalResponseError:
        raise HTTPException(422, "Invalid human response") from None
    session.add(DemoSubmission(ticket_id=ticket_id, final_response=ticket.final_response,
        response_origin=request.response_origin or ("ai_direct" if ticket.used_ai_suggestion else "manual")))
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return TicketPublic.model_validate(ticket, update={"document_context": document_context(session, ticket_id),
        "demo_submission": True})
