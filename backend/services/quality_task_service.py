"""DB-backed bounded tasks; wakeups are disposable, tasks are not.

Pending tasks survive restart. A stale running claim is failed/unknown, never
blindly replayed: a timed-out provider could already have charged the request.
"""
import os
from datetime import timedelta, timezone
from threading import Event, Thread
from uuid import UUID, uuid4

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select

from document_rag_models import DocumentRagDraft, DocumentRetrievalRun, utc_now
from models import Ticket
from quality_models import AiDailyBudget, QualityEvaluation
from services.document_retrieval_service import sources_for_run
from services.draft_generation_provider import DraftGenerationError
from services.operation_logging import logger
from services.quality_evaluation_service import RULE_VERSION, EvaluationValidationError, evaluate, prepare_evaluation_input, summarize


def quality_enabled():
    return os.getenv("QUALITY_EVALUATION_ENABLED", "false").lower() == "true"


def reserve_budget(session, kind, limit):
    if limit <= 0:
        return False
    key = utc_now().date().isoformat() + ":" + kind
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    session.execute(insert(AiDailyBudget.__table__).values(day_and_kind=key, reserved=0)
                    .on_conflict_do_nothing(index_elements=["day_and_kind"]))
    return session.execute(update(AiDailyBudget).where(
        AiDailyBudget.day_and_kind == key, AiDailyBudget.reserved < limit)
        .values(reserved=AiDailyBudget.reserved + 1)).rowcount == 1


def enqueue_evaluation(session, draft):
    # Called in the SAME transaction as the immutable draft insert.
    existing = session.exec(select(QualityEvaluation).where(
        QualityEvaluation.draft_id == draft.id, QualityEvaluation.rule_version == RULE_VERSION)).first()
    if existing:
        return existing
    task = QualityEvaluation(ticket_id=draft.ticket_id, draft_id=draft.id,
        retrieval_run_id=draft.retrieval_run_id, generation_model=draft.model, rule_version=RULE_VERSION)
    session.add(task)
    return task


def recover_interrupted(engine):
    with Session(engine) as session, session.begin():
        tasks = session.exec(select(QualityEvaluation).where(QualityEvaluation.status == "running")).all()
        for task in tasks:
            started = task.started_at
            if started and started.replace(tzinfo=started.tzinfo or timezone.utc) < utc_now() - timedelta(minutes=5):
                task.status, task.error_type = "failed", "interrupted_outcome_unknown"
                task.finished_at = utc_now()
                session.add(task)


def process_one(engine, evaluator=evaluate, *, evaluation_id=None):
    """Claim once and commit before any external call. No automatic model retry."""
    from services.demo_access_service import cloud_demo
    if cloud_demo() and os.getenv("DEMO_ALLOW_AI", "false").lower() != "true":
        return False
    recover_interrupted(engine)
    with Session(engine) as session, session.begin():
        query = select(QualityEvaluation).where(
            QualityEvaluation.status == "pending", QualityEvaluation.attempts < 2,
            QualityEvaluation.rule_version == RULE_VERSION)
        if evaluation_id is not None:
            query = query.where(QualityEvaluation.id == evaluation_id)
        task = session.exec(query.order_by(QualityEvaluation.created_at)
            .with_for_update(skip_locked=True)).first()
        if not task:
            return False
        claim, task_id = uuid4(), task.id
        claimed = session.execute(update(QualityEvaluation).where(
            QualityEvaluation.id == task_id, QualityEvaluation.status == "pending")
            .values(status="running", claim_token=claim, started_at=utc_now(), attempts=QualityEvaluation.attempts + 1))
        if claimed.rowcount != 1:
            return False
        if not reserve_budget(session, "evaluation", int(os.getenv("AI_EVALUATION_DAILY_LIMIT", "20"))):
            session.execute(update(QualityEvaluation).where(QualityEvaluation.id == task_id)
                .values(status="failed", error_type="daily_limit", finished_at=utc_now()))
            return True
    try:
        with Session(engine) as session:
            task = session.get(QualityEvaluation, task_id)
            draft = session.get(DocumentRagDraft, task.draft_id)
            ticket = session.get(Ticket, task.ticket_id)
            run = session.get(DocumentRetrievalRun, task.retrieval_run_id)
            if not draft or not ticket or not run or draft.ticket_id != ticket.id or run.ticket_id != ticket.id or draft.retrieval_run_id != run.id:
                raise DraftGenerationError("invalid_evaluation_ownership")
            if task.rule_version != RULE_VERSION:
                raise DraftGenerationError("unsupported_rule_version")
            sources = sources_for_run(session, run.id)
            evidence = prepare_evaluation_input(f"{ticket.subject}\n{ticket.description}", draft.internal_reply,
                {s.source_label: f"Document: {s.document_title}; Version: {s.version}; Section: {s.section}; "
                    f"Pages: {s.page_start}-{s.page_end}; Authority: {s.source_type}\n{s.content}" for s in sources})
        output = evaluator(evidence)
        # Validate injected adapters too; never trust the provider boundary alone.
        from services.quality_evaluation_service import validate_evaluation
        result = validate_evaluation(output.result.model_dump_json(), evidence)
        summary = summarize(result)
        values = dict(status="completed", result=result.model_dump(), score=summary["score"],
            major_risk=summary["major_risk"], evaluator_model=output.model, deployment_name=output.deployment,
            input_tokens=output.input_tokens, output_tokens=output.output_tokens, total_tokens=output.total_tokens,
            llm_latency_ms=output.latency_ms, error_type=None, finished_at=utc_now())
    except Exception as error:
        # Allowlisted codes only, no model payload, SQL values or exception text.
        reason = error.reason if isinstance(error, DraftGenerationError) else "evaluation_failed"
        values = dict(status="failed", error_type=reason, finished_at=utc_now())
        if isinstance(error, EvaluationValidationError):
            values.update(error.provider_metadata)
    with Session(engine) as session, session.begin():
        session.execute(update(QualityEvaluation).where(QualityEvaluation.id == task_id,
            QualityEvaluation.status == "running", QualityEvaluation.claim_token == claim).values(**values))
    return True


def retry_failed(session, task_id):
    task = session.exec(select(QualityEvaluation).where(QualityEvaluation.id == task_id).with_for_update()).first()
    # Unknown outcomes cannot safely be retried. Only explicit preflight/rejection.
    if not task or task.rule_version != RULE_VERSION or task.status != "failed" or task.attempts >= 2 or task.error_type not in {
        "missing_azure_configuration", "invalid_azure_configuration", "authentication_failed", "rate_limited", "daily_limit"}:
        return False
    task.status, task.error_type = "pending", None
    task.claim_token = None
    session.add(task)
    return True


def start_quality_worker(engine):
    stop = Event()
    def run():
        while not stop.is_set():
            try:
                processed = process_one(engine)
            except Exception:
                logger.warning('{"stage":"quality_worker","status":"failed","error_type":"task_storage_unavailable"}')
                processed = False
            stop.wait(0.2 if processed else 5)
    thread = Thread(target=run, name="quality-evaluation", daemon=True)
    thread.start()
    return stop, thread
