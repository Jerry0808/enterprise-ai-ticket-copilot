"""Read-only quality views plus an explicit bounded retry and simulated send."""
from collections import Counter
from datetime import timedelta, timezone
from hashlib import sha256
import json
import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from database import get_session
from document_rag_models import DocumentRagDraft, DocumentRetrievalRun, utc_now
from services.document_retrieval_service import sources_for_run
from models import Ticket, TicketResolveRequest, TicketPublic
from quality_models import DemoSubmission, QualityEvaluation
from services.demo_access_service import demo_email
from services.document_workflow_service import document_context
from services.quality_evaluation_service import EvaluationResult, RULE_VERSION, summarize
from services.quality_task_service import retry_failed, quality_enabled
from services.ticket_resolution_service import apply_ticket_resolution, InvalidFinalResponseError, TicketAlreadyResolvedError
from services.draft_quality_check_service import ManualProofreadRequest, PROOFREAD_VERSION

router = APIRouter()


def proofread_digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def proofread_context(session, draft):
    ticket = session.get(Ticket,draft.ticket_id)
    sources = sources_for_run(session,draft.retrieval_run_id)
    snapshot = [dict(source_id=s.source_label,title=s.document_title,version=s.version,
                     section=s.section,content=s.content) for s in sources]
    context = {"run":str(draft.retrieval_run_id),"customer_report":f"{ticket.subject}\n{ticket.description}",
               "verified_case_records":[],"sources":snapshot}
    return context,proofread_digest(context)


@router.get("/tickets/{ticket_id}/drafts/{draft_id}/proofread")
def get_proofreads(ticket_id: int, draft_id: UUID, session: Session = Depends(get_session)):
    draft = check_draft(session,ticket_id,draft_id)
    _, context_hash = proofread_context(session,draft)
    rows = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
        QualityEvaluation.rule_version.startswith(PROOFREAD_VERSION + ":"))
        .order_by(QualityEvaluation.created_at.desc(),QualityEvaluation.id.desc()).limit(201)).all()
    return {"ai_enabled":False,"rubric_version":PROOFREAD_VERSION,"original_content":draft.internal_reply,
        "original_hash":sha256(draft.internal_reply.encode()).hexdigest(),"evidence_context_hash":context_hash,
        "history_truncated":len(rows)>200,"reviews":[public_evaluation(row) for row in rows[:200]]}


@router.post("/tickets/{ticket_id}/drafts/{draft_id}/proofread")
def save_manual_proofread(ticket_id: int, draft_id: UUID, request: ManualProofreadRequest,
                         session: Session = Depends(get_session)):
    from services import draft_quality_check_service as checks
    from services.draft_generation_provider import DraftGenerationError
    from sqlalchemy.exc import IntegrityError
    if not session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).first():
        raise HTTPException(404,"Ticket not found")
    draft = check_draft(session,ticket_id,draft_id)
    content = draft.internal_reply if request.kind == "original" else request.content
    if request.kind == "original" and request.content is not None and request.content != content:
        raise HTTPException(409,"Original draft content mismatch")
    if not content or not content.strip() or len(content)>20000:
        raise HTTPException(422,"Reply must contain 1 to 20000 characters")
    context,context_hash = proofread_context(session,draft)
    snapshot = context["sources"]
    value = request.model_dump(exclude={"kind","content"})
    try:
        result = checks.validate_proofread(value,content,{s["source_id"] for s in snapshot})
    except DraftGenerationError as error:
        raise HTTPException(422,error.reason) from None
    content_hash = sha256(content.encode()).hexdigest()
    key = f"{PROOFREAD_VERSION}:{request.kind}:{content_hash}:{proofread_digest({'result':value,'context':context_hash})}"
    existing = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
        QualityEvaluation.rule_version == key)).first()
    if existing:
        return public_evaluation(existing)
    task = QualityEvaluation(ticket_id=ticket_id,draft_id=draft_id,retrieval_run_id=draft.retrieval_run_id,
        generation_model=draft.model,rule_version=key,status="completed",attempts=0,finished_at=utc_now())
    task.result = dict(engine=PROOFREAD_VERSION,rubric_version=PROOFREAD_VERSION,reviewer_type="human",
        kind=request.kind,reply_version=str(task.id),content=content,content_hash=content_hash,
        evidence_context_hash=context_hash,customer_report=context["customer_report"],verified_case_records=[],**result.model_dump(),
        **checks.proofread_metrics([getattr(result.scores,k) for k in checks.DIMENSIONS]),
        rule_issues=checks.rule_issues(content,{s["source_id"] for s in snapshot}),sources=snapshot)
    session.add(task)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        winner = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
            QualityEvaluation.rule_version == key)).one()
        return public_evaluation(winner)
    session.refresh(task)
    return public_evaluation(task)


def check_draft(session, ticket_id, draft_id):
    draft = session.get(DocumentRagDraft, draft_id)
    run = session.get(DocumentRetrievalRun, draft.retrieval_run_id) if draft else None
    if not draft or draft.ticket_id != ticket_id or not run or run.ticket_id != ticket_id:
        raise HTTPException(404, "Draft not found")
    return draft


def expire_check(session, task):
    if task and task.status == "running" and task.started_at:
        started = task.started_at.replace(tzinfo=task.started_at.tzinfo or timezone.utc)
        if started < utc_now() - timedelta(minutes=2):
            task.status, task.error_type = "failed", "interrupted_outcome_unknown"
            task.finished_at = utc_now()
            if task.result:
                task.result = dict(task.result, semantic_status="failed")
            session.add(task)
            session.commit()
    return task


@router.get("/tickets/{ticket_id}/drafts/{draft_id}/quality-check")
def get_draft_check(ticket_id: int, draft_id: UUID, session: Session = Depends(get_session)):
    from services.draft_quality_check_service import RULE_VERSION as CHECK_VERSION, semantic_enabled
    check_draft(session,ticket_id,draft_id)
    task = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
        QualityEvaluation.rule_version == CHECK_VERSION)).first()
    task = expire_check(session,task)
    return {"semantic_enabled":semantic_enabled(), "evaluation":public_evaluation(task) if task else None}


@router.post("/tickets/{ticket_id}/drafts/{draft_id}/quality-check")
def run_draft_check(ticket_id: int, draft_id: UUID, session: Session = Depends(get_session)):
    from services import draft_quality_check_service as checks
    from services.draft_generation_provider import DraftGenerationError
    from services.quality_task_service import reserve_budget
    from sqlalchemy.exc import IntegrityError
    # Serialize same-ticket requests; unique draft/rule remains a second guard.
    ticket = session.exec(select(Ticket).where(Ticket.id == ticket_id).with_for_update()).first()
    if not ticket:
        raise HTTPException(404,"Ticket not found")
    draft = check_draft(session,ticket_id,draft_id)
    existing = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
        QualityEvaluation.rule_version == checks.RULE_VERSION)).first()
    if existing:
        return {"semantic_enabled":checks.semantic_enabled(),"evaluation":public_evaluation(expire_check(session,existing))}
    sources = sources_for_run(session,draft.retrieval_run_id)
    source_text = {s.source_label:f"{s.document_title}; {s.version}; {s.section}\n{s.content}" for s in sources}
    data = checks.prepare_input(f"{ticket.subject}\n{ticket.description}",draft.internal_reply,source_text)
    enabled = checks.semantic_enabled()
    from services.demo_access_service import cloud_demo
    if enabled and cloud_demo() and os.getenv("DEMO_ALLOW_AI","false").lower() != "true":
        raise HTTPException(403,"AI calls disabled")
    if enabled and not reserve_budget(session,"draft_issue_check",int(os.getenv("AI_EVALUATION_DAILY_LIMIT","20"))):
        session.rollback()
        raise HTTPException(429,"Daily check limit reached")
    payload = dict(kind=checks.RULE_VERSION,rule_issues=checks.rule_issues(draft.internal_reply,set(source_text)),
        semantic_issues=[],semantic_status="running" if enabled else "disabled",
        input_hash=sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
        sources=[dict(source_id=s.source_label,title=s.document_title,version=s.version,
                      section=s.section,content=s.content) for s in sources])
    task = QualityEvaluation(ticket_id=ticket_id,draft_id=draft.id,retrieval_run_id=draft.retrieval_run_id,
        generation_model=draft.model,rule_version=checks.RULE_VERSION,status="running" if enabled else "completed",
        attempts=1 if enabled else 0,result=payload,started_at=utc_now(),finished_at=None if enabled else utc_now())
    session.add(task)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        winner = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft_id,
            QualityEvaluation.rule_version == checks.RULE_VERSION)).one()
        return {"semantic_enabled":enabled,"evaluation":public_evaluation(winner)}
    session.refresh(task)
    # Committed before SDK: timeout/reload/repeated request must not bill again.
    if enabled:
        try:
            output = checks.evaluate(data)
            if any(issue["quote"] not in draft.internal_reply for issue in output.issues):
                raise DraftGenerationError("check_quote_not_original")
            task.result = dict(payload,semantic_status="completed",semantic_issues=output.issues)
            for key,value in output.metadata.items(): setattr(task,key,value)
            task.status = "completed"
        except Exception as error:
            safe = {"timeout","authentication_failed","rate_limited","connection_failed","provider_unavailable",
                "provider_error","missing_azure_configuration","invalid_azure_configuration","invalid_check_output",
                "check_quote_not_in_draft","check_invalid_source","duplicate_check_issue","unexpected_check_model",
                "invalid_check_response","refusal","incomplete_output","check_quote_not_original"}
            task.error_type = error.reason if isinstance(error,DraftGenerationError) and error.reason in safe else "check_failed"
            task.status = "failed"
            task.result = dict(payload,semantic_status="failed")
            for key,value in getattr(error,"metadata",{}).items(): setattr(task,key,value)
        task.finished_at = utc_now()
        session.add(task)
        session.commit()
        session.refresh(task)
    return {"semantic_enabled":enabled,"evaluation":public_evaluation(task)}


def public_evaluation(task):
    return {name: getattr(task, name) for name in (
        "id", "ticket_id", "draft_id", "retrieval_run_id", "generation_model", "rule_version", "status",
        "attempts", "evaluator_model", "deployment_name", "result", "score", "major_risk", "error_type",
        "input_tokens", "output_tokens", "total_tokens", "llm_latency_ms", "created_at", "started_at", "finished_at")}


@router.get("/quality/tickets/{ticket_id}")
def ticket_quality(ticket_id: int, session: Session = Depends(get_session)):
    if not session.get(Ticket, ticket_id):
        raise HTTPException(404, "Ticket not found")
    draft = session.exec(select(DocumentRagDraft).where(DocumentRagDraft.ticket_id == ticket_id)
        .order_by(DocumentRagDraft.generated_at.desc(), DocumentRagDraft.id.desc())).first()
    task = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft.id,
        QualityEvaluation.rule_version == RULE_VERSION)).first() if draft else None
    if draft and not task:
        # Keep the same draft's historical failure/result visible. Never enqueue
        # or silently re-evaluate it just because the evaluator version changed.
        task = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft.id,
            QualityEvaluation.rule_version != "draft_issue_check_mvp_1",
            ~QualityEvaluation.rule_version.startswith(PROOFREAD_VERSION + ":"))
            .order_by(QualityEvaluation.created_at.desc(), QualityEvaluation.id.desc())).first()
    return {"enabled": quality_enabled(), "draft_id": draft.id if draft else None,
            "current_rule_version": RULE_VERSION,
            "evaluation_is_current": bool(task and task.rule_version == RULE_VERSION),
            "evaluation": public_evaluation(task) if task else None}


@router.get("/quality/summary")
def quality_summary(session: Session = Depends(get_session)):
    drafts = session.exec(select(DocumentRagDraft)).all()
    tasks = session.exec(select(QualityEvaluation).where(QualityEvaluation.rule_version == RULE_VERSION)).all()
    completed = [t for t in tasks if t.status == "completed"]
    summaries = [summarize(EvaluationResult.model_validate(t.result)) for t in completed]
    # Pass-rate denominator: completed, fully decidable drafts only. Uncertainty
    # remains visible and is excluded, not silently scored as pass/fail.
    decidable = [s for s in summaries if not s["uncertain"] and s["passed"] + s["failed"] > 0]
    counts = Counter(d["issue_type"] for t in completed for d in t.result.values() if d["issue_type"] != "none")
    return {"rule_version": RULE_VERSION, "scope": "persisted_demo_records_not_business_performance",
        "draft_count": len(drafts), "ticket_count": len({d.ticket_id for d in drafts}),
        "completed_count": len(completed), "decidable_count": len(decidable),
        "pass_rate": round(100 * sum(s["overall_pass"] for s in decidable) / len(decidable), 2) if decidable else None,
        "major_risk_count": sum(t.major_risk for t in completed),
        "uncertain_count": sum(s["uncertain"] > 0 for s in summaries),
        "failed_count": sum(t.status == "failed" for t in tasks),
        "pending_count": sum(t.status in ("pending", "running") for t in tasks),
        "unevaluated_count": len(drafts) - len(tasks), "issue_counts": dict(counts),
        "evaluations": [public_evaluation(t) for t in sorted(tasks, key=lambda t: t.created_at, reverse=True)[:100]]}


@router.get("/quality/evaluations/{evaluation_id}")
def evaluation_detail(evaluation_id: UUID, session: Session = Depends(get_session)):
    task = session.get(QualityEvaluation, evaluation_id)
    if not task:
        raise HTTPException(404, "Evaluation not found")
    draft = session.get(DocumentRagDraft, task.draft_id)
    ticket = session.get(Ticket, task.ticket_id)
    if not draft or not ticket or draft.ticket_id != ticket.id or draft.retrieval_run_id != task.retrieval_run_id:
        raise HTTPException(409, "Evaluation provenance mismatch")
    return {"evaluation": public_evaluation(task), "subject": ticket.subject, "customer_issue": ticket.description,
        "original_draft": draft.internal_reply, "final_response": ticket.final_response,
        "sources": [s.__dict__ for s in sources_for_run(session, task.retrieval_run_id)]}


@router.post("/quality/evaluations/{evaluation_id}/retry", status_code=202)
def retry_evaluation(evaluation_id: UUID, session: Session = Depends(get_session)):
    task = session.get(QualityEvaluation, evaluation_id)
    if task and task.rule_version != RULE_VERSION:
        raise HTTPException(409, "This evaluator cannot be retried by the legacy worker")
    if not quality_enabled() or not retry_failed(session, evaluation_id):
        raise HTTPException(409, "Retry unavailable: unknown outcomes are not automatically replayed; at most two attempts")
    session.commit()
    return {"status": "pending"}


@router.get("/demo/config")
def demo_config():
    return {"email_mode": "demo" if demo_email() else "live", "quality_enabled": quality_enabled()}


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
