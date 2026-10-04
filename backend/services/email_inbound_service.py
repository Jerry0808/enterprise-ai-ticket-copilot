from __future__ import annotations

import imaplib
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from typing import Callable, Protocol

from dotenv import load_dotenv
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from models import EmailMessage, EmailThreadContext, Ticket, TicketCreate
from services.operation_logging import observe_operation


BACKEND_DIR = Path(__file__).resolve().parents[1]
GMAIL_MESSAGE_ID_PATTERN = re.compile(rb"X-GM-MSGID\s+(\d+)")
GMAIL_THREAD_ID_PATTERN = re.compile(rb"X-GM-THRID\s+(\d+)")


class EmailProviderError(RuntimeError):
    """Raised when the configured inbox cannot return a trustworthy batch."""


class EmailPersistenceError(RuntimeError):
    """Raised when an inbound Email business action cannot be committed."""


@dataclass(frozen=True)
class InboundEmail:
    provider_message_id: str
    provider_thread_id: str
    sender_name: str
    sender_email: str
    subject: str
    plain_text_body: str
    received_at: datetime
    rfc_message_id: str = ""
    references_header: str = ""


@dataclass(frozen=True)
class EmailFetchBatch:
    fetched: int
    messages: tuple[InboundEmail, ...]
    malformed: int = 0
    skipped_duplicates: int = 0


@dataclass(frozen=True)
class EmailSyncResult:
    fetched: int
    created: int
    skipped_duplicates: int
    skipped_malformed: int
    ticket_ids: tuple[int, ...]


class EmailProvider(Protocol):
    def fetch_messages(self, limit: int, *, is_imported: Callable[[str], bool]) -> EmailFetchBatch: ...


class GmailImapProvider:
    """Reads a small, read-only batch from one configured Gmail inbox."""

    def __init__(
        self,
        *,
        username: str,
        app_password: str,
        host: str = "imap.gmail.com",
        port: int = 993,
        mailbox: str = "INBOX",
    ) -> None:
        self.username = username
        self.app_password = app_password
        self.host = host
        self.port = port
        self.mailbox = mailbox

    @classmethod
    def from_environment(cls) -> GmailImapProvider:
        load_dotenv(BACKEND_DIR / ".env")
        username = os.getenv("EMAIL_IMAP_USERNAME", "").strip()
        app_password = (
            os.getenv("EMAIL_IMAP_APP_PASSWORD", "").replace(" ", "").strip()
        )
        if not username or not app_password:
            raise EmailProviderError(
                "Inbound Email is not configured on this backend."
            )

        host = os.getenv("EMAIL_IMAP_HOST", "imap.gmail.com").strip()
        mailbox = os.getenv("EMAIL_IMAP_MAILBOX", "INBOX").strip()
        try:
            port = int(os.getenv("EMAIL_IMAP_PORT", "993"))
        except ValueError as error:
            raise EmailProviderError("EMAIL_IMAP_PORT must be an integer.") from error

        return cls(
            username=username,
            app_password=app_password,
            host=host,
            port=port,
            mailbox=mailbox,
        )

    def fetch_messages(self, limit: int, *, is_imported: Callable[[str], bool]) -> EmailFetchBatch:
        client: imaplib.IMAP4_SSL | None = None
        try:
            client = imaplib.IMAP4_SSL(self.host, self.port, timeout=20)
            client.login(self.username, self.app_password)
            status, _ = client.select(self.mailbox, readonly=True)
            if status != "OK":
                raise EmailProviderError("The configured inbox cannot be selected.")

            status, search_data = client.uid("search", None, "UNSEEN")
            if status != "OK" or not search_data:
                raise EmailProviderError("The configured inbox cannot be searched.")

            # PEEK leaves messages unread. Scan past imported candidates rather
            # than repeatedly limiting the same newest unread window.
            message_uids = reversed(search_data[0].split())
            messages: list[InboundEmail] = []
            malformed = 0
            fetched = 0
            duplicates = 0
            for uid in message_uids:
                if len(messages) >= limit:
                    break
                fetched += 1
                status, payload = client.uid(
                    "fetch",
                    uid,
                    "(BODY.PEEK[] X-GM-MSGID X-GM-THRID)",
                )
                if status != "OK" or not payload:
                    malformed += 1
                    continue

                try:
                    raw_message, metadata = self._extract_fetch_payload(payload)
                    message = self._parse_message(raw_message, metadata)
                    if is_imported(message.provider_message_id):
                        duplicates += 1
                    else:
                        messages.append(message)
                except (LookupError, TypeError, UnicodeError, ValueError):
                    malformed += 1

            return EmailFetchBatch(
                fetched=fetched,
                messages=tuple(messages),
                malformed=malformed,
                skipped_duplicates=duplicates,
            )
        except EmailProviderError:
            raise
        except (imaplib.IMAP4.error, OSError) as error:
            raise EmailProviderError(
                "The configured Email provider is temporarily unavailable."
            ) from error
        finally:
            if client is not None:
                try:
                    client.logout()
                except (imaplib.IMAP4.error, OSError):
                    pass

    @staticmethod
    def _extract_fetch_payload(payload: list) -> tuple[bytes, bytes]:
        for item in payload:
            if (
                isinstance(item, tuple)
                and len(item) >= 2
                and isinstance(item[0], bytes)
                and isinstance(item[1], bytes)
            ):
                return item[1], item[0]
        raise ValueError("The provider returned no readable Email body.")

    @staticmethod
    def _parse_message(raw_message: bytes, metadata: bytes) -> InboundEmail:
        message_id_match = GMAIL_MESSAGE_ID_PATTERN.search(metadata)
        thread_id_match = GMAIL_THREAD_ID_PATTERN.search(metadata)
        if not message_id_match or not thread_id_match:
            raise ValueError("The provider response omitted Gmail message identity.")

        message = message_from_bytes(raw_message, policy=policy.default)
        sender_name, sender_email = parseaddr(str(message.get("From", "")))
        sender_email = sender_email.strip().lower()
        if not sender_email:
            raise ValueError("The Email sender address is missing.")

        body = GmailImapProvider._extract_plain_text(message)
        if not body:
            raise ValueError("The Email has no supported plain-text body.")

        subject = str(message.get("Subject", "")).strip() or "(無主旨)"
        received_at = GmailImapProvider._parse_received_at(message)
        rfc_message_id = GmailImapProvider._safe_thread_header(
            message.get("Message-ID")
        )
        references_header = GmailImapProvider._safe_thread_header(
            message.get("References")
        )
        return InboundEmail(
            provider_message_id=(
                f"gmail:{message_id_match.group(1).decode('ascii')}"
            ),
            provider_thread_id=(
                f"gmail:{thread_id_match.group(1).decode('ascii')}"
            ),
            sender_name=sender_name.strip(),
            sender_email=sender_email,
            subject=subject,
            plain_text_body=body,
            received_at=received_at,
            rfc_message_id=rfc_message_id,
            references_header=references_header,
        )

    @staticmethod
    def _safe_thread_header(value: object) -> str:
        if value is None:
            return ""
        raw = str(value)
        if "\r" in raw or "\n" in raw:
            return ""
        return " ".join(raw.split())

    @staticmethod
    def _extract_plain_text(message: Message) -> str:
        if not message.is_multipart():
            if message.get_content_type() != "text/plain":
                return ""
            return str(message.get_content()).strip()

        text_parts: list[str] = []
        for part in message.walk():
            if part.get_content_type() != "text/plain":
                continue
            if part.get_content_disposition() == "attachment":
                continue
            text = str(part.get_content()).strip()
            if text:
                text_parts.append(text)
        return "\n\n".join(text_parts)

    @staticmethod
    def _parse_received_at(message: Message) -> datetime:
        date_header = message.get("Date")
        if not date_header:
            return datetime.now(timezone.utc)
        try:
            received_at = parsedate_to_datetime(str(date_header))
        except (TypeError, ValueError) as error:
            raise ValueError("The Email Date header is invalid.") from error
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        return received_at.astimezone(timezone.utc)


def create_email_provider_from_environment() -> EmailProvider:
    return GmailImapProvider.from_environment()


@observe_operation("email_inbound_sync")
def sync_inbound_email(
    *,
    session: Session,
    provider: EmailProvider,
    limit: int,
) -> EmailSyncResult:
    def is_imported(message_id: str) -> bool:
        return session.exec(select(EmailMessage.id).where(
            EmailMessage.provider_message_id == message_id
        )).first() is not None

    batch = provider.fetch_messages(limit, is_imported=is_imported)
    created_ticket_ids: list[int] = []
    skipped_duplicates = batch.skipped_duplicates
    skipped_malformed = batch.malformed

    for message in batch.messages:
        if len(created_ticket_ids) >= limit:
            break
        if (
            not message.provider_message_id.strip()
            or not message.provider_thread_id.strip()
            or not message.sender_email.strip()
            or not message.plain_text_body.strip()
        ):
            skipped_malformed += 1
            continue

        existing = session.exec(
            select(EmailMessage).where(
                EmailMessage.provider_message_id == message.provider_message_id
            )
        ).first()
        if existing:
            skipped_duplicates += 1
            continue

        intake = TicketCreate(
            customer_name=message.sender_name or message.sender_email,
            customer_email=message.sender_email,
            subject=message.subject,
            description=message.plain_text_body,
            channel="email",
        )
        ticket = Ticket.model_validate(intake)
        try:
            session.add(ticket)
            session.flush()
            if ticket.id is None:
                raise EmailPersistenceError(
                    "The database did not assign a Ticket ID."
                )

            email_message = EmailMessage(
                ticket_id=ticket.id,
                provider_message_id=message.provider_message_id,
                provider_thread_id=message.provider_thread_id,
                direction="inbound",
                sender_email=message.sender_email,
                received_at=message.received_at,
            )
            session.add(email_message)
            session.flush()
            if email_message.id is None:
                raise EmailPersistenceError(
                    "The database did not assign an EmailMessage ID."
                )
            if message.rfc_message_id:
                session.add(
                    EmailThreadContext(
                        email_message_id=email_message.id,
                        rfc_message_id=message.rfc_message_id,
                        references_header=message.references_header,
                    )
                )
            session.commit()
            created_ticket_ids.append(ticket.id)
        except IntegrityError as error:
            session.rollback()
            duplicate = session.exec(
                select(EmailMessage).where(
                    EmailMessage.provider_message_id
                    == message.provider_message_id
                )
            ).first()
            if duplicate:
                skipped_duplicates += 1
                continue
            raise EmailPersistenceError(
                "Inbound Email persistence violated a database constraint."
            ) from error
        except EmailPersistenceError:
            session.rollback()
            raise
        except Exception as error:
            session.rollback()
            raise EmailPersistenceError(
                "Inbound Email persistence failed."
            ) from error

    return EmailSyncResult(
        fetched=batch.fetched,
        created=len(created_ticket_ids),
        skipped_duplicates=skipped_duplicates,
        skipped_malformed=skipped_malformed,
        ticket_ids=tuple(created_ticket_ids),
    )
