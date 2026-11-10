"""Shared persistence boundary; AI and email are deliberately separate actions."""
from models import Ticket, TicketCreate


def persist_ticket(session, ticket: TicketCreate) -> Ticket:
    record = Ticket.model_validate(ticket)
    session.add(record)
    session.commit()
    session.refresh(record)
    return record
