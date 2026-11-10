"""Opt-in synthetic support intake. Separate credential; never grants agent access."""
import hmac
import os
import re
from collections import deque
from threading import Lock
from time import monotonic

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from database import get_session
from models import TicketCreate
from services.ticket_creation_service import persist_ticket
from services.demo_access_service import local_no_auth, valid_local_demo_settings, loopback_request

router = APIRouter()
_submissions = deque()
_lock = Lock()


def authorize_support(request: Request, x_support_code: str = Header(default="")):
    configured = os.getenv("SUPPORT_FORM_CODE", "")
    if os.getenv("SUPPORT_FORM_ENABLED", "false").lower() != "true":
        raise HTTPException(503, "Support demo is not enabled")
    if local_no_auth():
        if not valid_local_demo_settings() or not loopback_request(request):
            raise HTTPException(403, "Local demo requires a direct loopback connection")
    else:
        authorize_support_code(configured, x_support_code)
    enforce_submission_limit()


def authorize_support_code(configured, x_support_code):
    if len(configured) < 16:
        raise HTTPException(503, "Support demo is not enabled")
    # Do not permit the agent password to double as a public-intake credential.
    if configured == os.getenv("DEMO_ACCESS_PASSWORD"):
        raise HTTPException(503, "Support demo requires a separate credential")
    if not hmac.compare_digest(x_support_code.encode(), configured.encode()):
        raise HTTPException(401, "Support access code required")


def enforce_submission_limit():
    # Single-process demo protection, not a distributed/public-site rate limiter.
    with _lock:
        now = monotonic()
        while _submissions and now - _submissions[0] >= 60:
            _submissions.popleft()
        if len(_submissions) >= 5:
            raise HTTPException(429, "Support demo submission limit reached", headers={"Retry-After":"60"})
        _submissions.append(now)


class SupportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    customer_name: str = Field(min_length=1, max_length=80)
    customer_email: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=5000)

    @field_validator("customer_email")
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email format")
        return value


class SupportReceipt(BaseModel):
    ticket_number: str
    subject: str


@router.post("/support/tickets", status_code=201, response_model=SupportReceipt,
             dependencies=[Depends(authorize_support)])
def submit_support(request: SupportRequest, background_tasks: BackgroundTasks, http_request: Request, session: Session = Depends(get_session)):
    from services.quality_demo_intake_service import prepare, complete
    slot = prepare(request, http_request)
    try:
        ticket = persist_ticket(session, TicketCreate(**request.model_dump(), channel="web_form"))
        complete(slot, ticket)
    except SQLAlchemyError:
        session.rollback()
        # A commit/response failure can have an unknown outcome: never invite blind retry.
        raise HTTPException(503, "Submission outcome unknown; contact demo operator before retrying") from None
    from services.draft_task_service import enqueue
    enqueue(background_tasks, session.get_bind(), ticket.id)
    return SupportReceipt(ticket_number=f"TK-{ticket.id:04d}", subject=ticket.subject)
