from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage as StandardEmailMessage
from email.utils import make_msgid, parseaddr
from pathlib import Path
from typing import Literal, Protocol

from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from models import (
    EmailMessage,
    EmailOutboundDelivery,
    EmailThreadContext,
    Ticket,
)
from services.ticket_resolution_service import (
    InvalidFinalResponseError,
    TicketAlreadyResolvedError,
    apply_ticket_resolution,
)
from services.operation_logging import observe_operation


BACKEND_DIR = Path(__file__).resolve().parents[1]


class EmailOutboundError(RuntimeError):
    """Base error for a controlled Email outbound business failure."""


class EmailOutboundConfigurationError(EmailOutboundError):
    pass


class EmailOutboundProviderError(EmailOutboundError):
    """Submission definitely did not occur or SMTP explicitly rejected it."""


class EmailSubmissionUncertainError(EmailOutboundError):
    """Acceptance may have happened but acknowledgment was not received."""


class EmailTicketNotFoundError(EmailOutboundError):
    pass


class NonEmailTicketError(EmailOutboundError):
    pass


class InboundEmailContextMissingError(EmailOutboundError):
    pass


class DuplicateEmailDeliveryError(EmailOutboundError):
    pass


class EmailPostSendPersistenceError(EmailOutboundError):
    """SMTP accepted the message, but the database commit was not confirmed."""


@dataclass(frozen=True)
class OutboundEmail:
    sender_email: str
    recipient_email: str
    subject: str
    plain_text_body: str
    rfc_message_id: str
    in_reply_to: str = ""
    references_header: str = ""


@dataclass(frozen=True)
class EmailSubmissionReceipt:
    rfc_message_id: str
    submitted_at: datetime


@dataclass(frozen=True)
class SendAndResolveResult:
    ticket: Ticket
    delivery: EmailOutboundDelivery


class EmailOutboundProvider(Protocol):
    @property
    def sender_email(self) -> str: ...

    def submit(self, message: OutboundEmail) -> EmailSubmissionReceipt: ...


def _validated_email_address(value: str, field_name: str) -> str:
    raw = value.strip()
    if "\r" in raw or "\n" in raw:
        raise EmailOutboundError(f"{field_name} contains an invalid header.")
    _, address = parseaddr(raw)
    normalized = address.strip().lower()
    if not normalized or "@" not in normalized or normalized != raw.lower():
        raise EmailOutboundError(f"{field_name} is not a valid Email address.")
    return normalized


def _validated_header(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not normalized or "\r" in normalized or "\n" in normalized:
        raise EmailOutboundError(f"{field_name} is not a valid Email header.")
    return normalized


class GmailSmtpProvider:
    """Submits one plain-text message through the configured Gmail account."""

    def __init__(
        self,
        *,
        username: str,
        app_password: str,
        host: str = "smtp.gmail.com",
        port: int = 465,
    ) -> None:
        self._sender_email = _validated_email_address(
            username,
            "SMTP username",
        )
        self.app_password = app_password
        self.host = host
        self.port = port

    @property
    def sender_email(self) -> str:
        return self._sender_email

    @classmethod
    def from_environment(cls) -> GmailSmtpProvider:
        load_dotenv(BACKEND_DIR / ".env")
        username = (
            os.getenv("EMAIL_SMTP_USERNAME")
            or os.getenv("EMAIL_IMAP_USERNAME")
            or ""
        ).strip()
        app_password = (
            os.getenv("EMAIL_SMTP_APP_PASSWORD")
            or os.getenv("EMAIL_IMAP_APP_PASSWORD")
            or ""
        ).replace(" ", "").strip()
        if not username or not app_password:
            raise EmailOutboundConfigurationError(
                "Outbound Email is not configured on this backend."
            )

        host = os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com").strip()
        try:
            port = int(os.getenv("EMAIL_SMTP_PORT", "465"))
        except ValueError as error:
            raise EmailOutboundConfigurationError(
                "EMAIL_SMTP_PORT must be an integer."
            ) from error

        return cls(
            username=username,
            app_password=app_password,
            host=host,
            port=port,
        )

    def submit(self, message: OutboundEmail) -> EmailSubmissionReceipt:
        email = StandardEmailMessage()
        email["From"] = message.sender_email
        email["To"] = message.recipient_email
        email["Subject"] = message.subject
        email["Message-ID"] = message.rfc_message_id
        if message.in_reply_to:
            email["In-Reply-To"] = message.in_reply_to
        if message.references_header:
            email["References"] = message.references_header
        email.set_content(message.plain_text_body)

        client = None
        submitting = False
        try:
            context = ssl.create_default_context()
            client = smtplib.SMTP_SSL(
                self.host,
                self.port,
                context=context,
                timeout=30,
            )
            client.login(self.sender_email, self.app_password)
            submitting = True
            refused = client.send_message(email)
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as error:
            raise EmailOutboundProviderError("SMTP explicitly rejected submission.") from error
        except (OSError, smtplib.SMTPException) as error:
            if submitting:
                raise EmailSubmissionUncertainError(
                    "Email submission is uncertain. Verify Sent mail before retrying."
                ) from error
            raise EmailOutboundProviderError(
                "Email submission did not start."
            ) from error
        finally:
            if client is not None:
                # Cleanup cannot undo a received SMTP acknowledgment.
                try:
                    client.close()
                except (OSError, smtplib.SMTPException):
                    pass

        if refused:
            raise EmailOutboundProviderError(
                "The Email provider refused at least one recipient."
            )

        return EmailSubmissionReceipt(
            rfc_message_id=message.rfc_message_id,
            submitted_at=datetime.now(timezone.utc),
        )


def create_email_outbound_provider_from_environment() -> EmailOutboundProvider:
    return GmailSmtpProvider.from_environment()


def _reply_subject(subject: str) -> str:
    safe_subject = _validated_header(subject, "Ticket subject")
    if safe_subject.lower().startswith("re:"):
        return safe_subject
    return f"Re: {safe_subject}"


def _build_references(
    *,
    references_header: str,
    parent_message_id: str,
) -> str:
    values = references_header.split()
    if parent_message_id and parent_message_id not in values:
        values.append(parent_message_id)
    return " ".join(values)


@observe_operation("email_outbound_send")
def send_email_reply_and_resolve(
    *,
    session: Session,
    ticket_id: int,
    final_response: str,
    provider: EmailOutboundProvider,
    response_origin: Literal["manual", "ai_direct", "ai_edited"] | None = None,
) -> SendAndResolveResult:
    ticket = session.exec(
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .with_for_update()
    ).one_or_none()
    if not ticket:
        raise EmailTicketNotFoundError(ticket_id)
    if ticket.channel.lower() != "email":
        raise NonEmailTicketError(ticket_id)
    if ticket.status.lower() == "resolved":
        raise TicketAlreadyResolvedError(ticket.id)

    existing_delivery = session.exec(
        select(EmailOutboundDelivery).where(
            EmailOutboundDelivery.ticket_id == ticket_id
        )
    ).one_or_none()
    if existing_delivery:
        raise DuplicateEmailDeliveryError(ticket_id)

    inbound_message = session.exec(
        select(EmailMessage)
        .where(
            EmailMessage.ticket_id == ticket_id,
            EmailMessage.direction == "inbound",
        )
        .order_by(EmailMessage.received_at.desc(), EmailMessage.id.desc())
    ).first()
    if not inbound_message or inbound_message.id is None:
        raise InboundEmailContextMissingError(ticket_id)

    thread_context = session.exec(
        select(EmailThreadContext).where(
            EmailThreadContext.email_message_id == inbound_message.id
        )
    ).one_or_none()
    recipient = _validated_email_address(
        ticket.customer_email,
        "Ticket customer_email",
    )
    sender = _validated_email_address(
        provider.sender_email,
        "SMTP sender",
    )
    normalized_response = final_response.strip()
    if not normalized_response:
        raise InvalidFinalResponseError(
            "A non-empty human-approved Final Response is required."
        )

    # Validate provenance before the external side effect; apply to the real
    # ticket only after SMTP accepts. No temporary resolved state is flushed.
    preview = Ticket.model_validate(ticket)
    apply_ticket_resolution(ticket=preview, final_response=normalized_response,
                            response_origin=response_origin)

    sender_domain = sender.rsplit("@", 1)[1]
    outbound_message_id = make_msgid(domain=sender_domain)
    parent_message_id = thread_context.rfc_message_id if thread_context else ""
    references_header = _build_references(
        references_header=(
            thread_context.references_header if thread_context else ""
        ),
        parent_message_id=parent_message_id,
    )
    outbound = OutboundEmail(
        sender_email=sender,
        recipient_email=recipient,
        subject=_reply_subject(ticket.subject),
        plain_text_body=normalized_response,
        rfc_message_id=outbound_message_id,
        in_reply_to=parent_message_id,
        references_header=references_header,
    )

    try:
        receipt = provider.submit(outbound)
    except EmailOutboundError:
        session.rollback()
        raise
    except Exception as error:
        session.rollback()
        raise EmailSubmissionUncertainError(
            "Email submission could not be confirmed. Verify Sent mail before retrying."
        ) from error
    if receipt.rfc_message_id != outbound.rfc_message_id:
        session.rollback()
        raise EmailSubmissionUncertainError(
            "The Email provider returned an unexpected message identity."
        )

    delivery = EmailOutboundDelivery(
        ticket_id=ticket_id,
        inbound_email_message_id=inbound_message.id,
        recipient_email=recipient,
        subject=outbound.subject,
        plain_text_body=normalized_response,
        rfc_message_id=receipt.rfc_message_id,
        in_reply_to=outbound.in_reply_to,
        references_header=outbound.references_header,
        submitted_at=receipt.submitted_at,
    )
    apply_ticket_resolution(
        ticket=ticket,
        final_response=normalized_response,
        response_origin=response_origin,
    )
    session.add(delivery)
    session.add(ticket)
    try:
        session.commit()
        session.refresh(ticket)
        session.refresh(delivery)
    except SQLAlchemyError as error:
        session.rollback()
        raise EmailPostSendPersistenceError(
            "Email submission succeeded, but persistence was not confirmed."
        ) from error

    return SendAndResolveResult(ticket=ticket, delivery=delivery)
