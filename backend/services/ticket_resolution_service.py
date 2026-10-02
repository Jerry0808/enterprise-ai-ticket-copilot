from __future__ import annotations

from sqlmodel import Session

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
    ticket.status = "resolved"
    ticket.final_response = normalized_response
    ticket.used_ai_suggestion = bool(ai_draft)
    ticket.was_human_edited = bool(
        ai_draft and normalized_response != ai_draft
    )
    return ticket


def resolve_ticket(
    *,
    session: Session,
    ticket_id: int,
    final_response: str,
) -> Ticket:
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise TicketNotFoundError(ticket_id)

    apply_ticket_resolution(
        ticket=ticket,
        final_response=final_response,
    )
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    return ticket
