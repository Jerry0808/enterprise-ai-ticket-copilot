from __future__ import annotations

from sqlmodel import Session
from typing import Literal

from models import Ticket


class TicketResolutionError(RuntimeError):
    """Base error for invalid Ticket resolution business actions."""


class TicketNotFoundError(TicketResolutionError):
    pass


class TicketAlreadyResolvedError(TicketResolutionError):
    pass


class InvalidFinalResponseError(TicketResolutionError):
    pass


def apply_ticket_resolution(
    *,
    ticket: Ticket,
    final_response: str,
    response_origin: Literal["manual", "ai_direct", "ai_edited"] | None = None,
) -> Ticket:
    """Apply the canonical resolve and provenance rules without committing."""
    normalized_response = final_response.strip()
    if not normalized_response:
        raise InvalidFinalResponseError(
            "A non-empty human-approved Final Response is required."
        )
    if ticket.status.lower() == "resolved":
        raise TicketAlreadyResolvedError(ticket.id)

    ai_draft = ticket.ai_suggested_reply.strip()
    # Legacy callers can prove exact reuse, not editing intent. New callers
    # report the editor's observed starting source, not text similarity.
    origin = response_origin or ("ai_direct" if ai_draft and normalized_response == ai_draft else "manual")
    if origin == "ai_direct" and normalized_response != ai_draft:
        raise InvalidFinalResponseError("The AI draft changed; review the current source before submitting.")
    if origin == "ai_edited" and not ai_draft:
        raise InvalidFinalResponseError("An AI editing source is required.")
    ticket.status = "resolved"
    ticket.final_response = normalized_response
    ticket.used_ai_suggestion = origin != "manual"
    ticket.was_human_edited = origin == "ai_edited"
    return ticket


def resolve_ticket(
    *,
    session: Session,
    ticket_id: int,
    final_response: str,
    response_origin: Literal["manual", "ai_direct", "ai_edited"] | None = None,
) -> Ticket:
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise TicketNotFoundError(ticket_id)

    apply_ticket_resolution(
        ticket=ticket,
        final_response=final_response,
        response_origin=response_origin,
    )
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return ticket
