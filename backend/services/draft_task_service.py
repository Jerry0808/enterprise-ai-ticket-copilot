"""Single-process local-demo dispatch; never a durable/distributed job queue.

Tickets/drafts remain in PostgreSQL. On process restart an unfinished task is
unknown, not failed: never restart a paid call merely because a page reloaded.
"""
import os
from threading import Lock
from weakref import WeakKeyDictionary

from fastapi import HTTPException
from sqlmodel import Session

from models import Ticket
from services.operation_logging import logger

_lock = Lock()
_states = WeakKeyDictionary()


def enabled():
    return (os.getenv("AUTO_DRAFT_ON_CREATE", "false").lower() == "true"
            and os.getenv("RAG_MODE", "legacy") == "document"
            and os.getenv("APP_ENV", "local") == "local")


def status(engine, ticket):
    if not enabled():
        return None
    if ticket.ai_suggested_reply.strip():
        return "ready"
    with _lock:
        return _states.get(engine, {}).get(ticket.id, "unknown")


def enqueue(background_tasks, engine, ticket_id):
    """Called only after persist_ticket committed; failure cannot undo intake."""
    if not enabled():
        return
    with _lock:
        states = _states.setdefault(engine, {})
        if ticket_id in states:
            return
        states[ticket_id] = "pending"
    try:
        background_tasks.add_task(_execute, engine, ticket_id)
    except Exception:
        with _lock:
            _states[engine][ticket_id] = "failed"
        logger.warning('{"stage":"draft_enqueue","status":"failed","error_type":"dispatch_unavailable"}')


def retry(engine, ticket_id):
    # One authoritative claim protects double clicks and independent agent tabs.
    with _lock:
        states = _states.setdefault(engine, {})
        if states.get(ticket_id) != "failed":
            raise HTTPException(409, "Draft is running, ready or unconfirmed; reload before retrying")
        states[ticket_id] = "pending"
    return _execute(engine, ticket_id)


def _execute(engine, ticket_id):
    from services.document_workflow_service import run_document_workflow
    with _lock:
        if _states.get(engine, {}).get(ticket_id) != "pending":
            return
        _states[engine][ticket_id] = "running"
    final = "unknown"
    try:
        with Session(engine) as session:
            ticket = session.get(Ticket, ticket_id)
            if not ticket or ticket.status.lower() == "resolved" or ticket.ai_suggested_reply.strip():
                final = "ready" if ticket and ticket.ai_suggested_reply.strip() else "unknown"
                return
        result = run_document_workflow(engine=engine, ticket_id=ticket_id)
        final = "ready" if result.reply.status == "succeeded" else "failed"
        return result
    except Exception:
        # Unexpected/persistence failures may have an ambiguous outcome.
        logger.warning('{"stage":"auto_draft","status":"failed","error_type":"unconfirmed_outcome"}')
    finally:
        with _lock:
            _states[engine][ticket_id] = final
