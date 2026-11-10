from datetime import datetime, timezone
from email.message import EmailMessage as StandardEmailMessage
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

import main
from models import (
    EmailMessage,
    EmailThreadContext,
    Ticket,
    TicketAiWorkflowResponse,
    TicketAiWorkflowRetrievalResult,
    TicketAiWorkflowStageResult,
)
from services.email_inbound_service import (
    EmailFetchBatch,
    EmailProviderError,
    GmailImapProvider,
    InboundEmail,
)
from support import BackendTestCase


class FakeEmailProvider:
    def __init__(self, batch: EmailFetchBatch | None = None) -> None:
        self.batch = batch

    def fetch_messages(self, limit: int, *, is_imported) -> EmailFetchBatch:
        if self.batch is None:
            raise EmailProviderError("Provider unavailable")
        return self.batch


def sample_email(**overrides) -> InboundEmail:
    values = {
        "provider_message_id": "gmail:1001",
        "provider_thread_id": "gmail:2001",
        "sender_name": "王小明",
        "sender_email": "customer@example.com",
        "subject": "付款問題",
        "plain_text_body": "我的信用卡付款失敗，請協助確認。",
        "received_at": datetime(2026, 9, 28, 3, 0, tzinfo=timezone.utc),
        "rfc_message_id": "<customer-message@example.com>",
        "references_header": "<earlier-message@example.com>",
    }
    values.update(overrides)
    return InboundEmail(**values)


def workflow_result(
    ticket_id: int,
    *,
    analysis_status: str = "succeeded",
) -> TicketAiWorkflowResponse:
    return TicketAiWorkflowResponse(
        ticket_id=ticket_id,
        analysis=TicketAiWorkflowStageResult(status=analysis_status),
        retrieval=TicketAiWorkflowRetrievalResult(
            status="succeeded",
            knowledge_ids=["KB-TEST"],
        ),
        reply=TicketAiWorkflowStageResult(status="succeeded"),
    )


class EmailInboundTests(BackendTestCase):
    def test_imported_newest_unread_messages_do_not_starve_older_mail(self):
        from unittest.mock import MagicMock
        from services.email_inbound_service import sync_inbound_email

        imap = MagicMock()
        imap.select.return_value = ("OK", [])
        def uid_call(command, *args):
            if command == "search":
                return "OK", [b"1 2 3"]
            uid = args[0].decode()
            email = StandardEmailMessage()
            email["From"] = "customer@example.com"
            email["Subject"] = f"Message {uid}"
            email["Message-ID"] = f"<message-{uid}@example.com>"
            email.set_content("Please help with my order.")
            return "OK", [(f"X-GM-MSGID {uid} X-GM-THRID {uid}".encode(), email.as_bytes())]
        imap.uid.side_effect = uid_call
        provider = GmailImapProvider(username="synthetic@example.com", app_password="fake")
        with patch("services.email_inbound_service.imaplib.IMAP4_SSL", return_value=imap):
            with Session(self.engine) as session:
                first = sync_inbound_email(session=session, provider=provider, limit=2)
                second = sync_inbound_email(session=session, provider=provider, limit=2)
                third = sync_inbound_email(session=session, provider=provider, limit=2)
                self.assertEqual((first.created, second.created, third.created), (2, 1, 0))
                self.assertEqual(second.skipped_duplicates, 2)
                self.assertEqual(len(session.exec(select(Ticket)).all()), 3)
        imap.select.assert_called_with("INBOX", readonly=True)
        self.assertTrue(all("BODY.PEEK" in call.args[2] for call in imap.uid.call_args_list if call.args[0] == "fetch"))

    def sync(self, provider: FakeEmailProvider):
        with (
            patch.object(
                main,
                "create_email_provider_from_environment",
                return_value=provider,
            ),
            patch.object(
                main,
                "run_ticket_ai_workflow",
                side_effect=lambda **values: workflow_result(
                    values["ticket_id"]
                ),
            ),
        ):
            return self.client.post("/email/inbound/sync?limit=5")

    def test_valid_email_creates_normalized_ticket_and_mapping(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )

        response = self.sync(provider)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["created"], 1)
        self.assertEqual(payload["ticket_ids"], [1])
        with Session(self.engine) as session:
            ticket = session.get(Ticket, 1)
            mapping = session.exec(select(EmailMessage)).one()
            thread_context = session.exec(select(EmailThreadContext)).one()
            self.assertEqual(ticket.customer_name, "王小明")
            self.assertEqual(ticket.customer_email, "customer@example.com")
            self.assertEqual(ticket.subject, "付款問題")
            self.assertEqual(
                ticket.description,
                "我的信用卡付款失敗，請協助確認。",
            )
            self.assertEqual(ticket.channel, "email")
            self.assertEqual(mapping.ticket_id, ticket.id)
            self.assertEqual(mapping.provider_message_id, "gmail:1001")
            self.assertEqual(mapping.provider_thread_id, "gmail:2001")
            self.assertEqual(mapping.direction, "inbound")
            self.assertEqual(mapping.sender_email, "customer@example.com")
            self.assertEqual(
                thread_context.email_message_id,
                mapping.id,
            )
            self.assertEqual(
                thread_context.rfc_message_id,
                "<customer-message@example.com>",
            )

    def test_duplicate_provider_message_creates_only_one_ticket(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )

        first = self.sync(provider)
        second = self.sync(provider)

        self.assertEqual(first.json()["created"], 1)
        self.assertEqual(second.json()["created"], 0)
        self.assertEqual(second.json()["skipped_duplicates"], 1)
        self.assertEqual(self.count_tickets(), 1)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(EmailMessage)).all()), 1)

    def test_database_rejects_duplicate_provider_message_id(self):
        first_ticket = self.create_ticket(subject="First")
        second_ticket = self.create_ticket(subject="Second")
        with Session(self.engine) as session:
            session.add(
                EmailMessage(
                    ticket_id=first_ticket.id,
                    provider_message_id="gmail:duplicate",
                    provider_thread_id="gmail:thread-1",
                    sender_email="first@example.com",
                    received_at=datetime.now(timezone.utc),
                )
            )
            session.commit()
            session.add(
                EmailMessage(
                    ticket_id=second_ticket.id,
                    provider_message_id="gmail:duplicate",
                    provider_thread_id="gmail:thread-2",
                    sender_email="second@example.com",
                    received_at=datetime.now(timezone.utc),
                )
            )
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_provider_failure_creates_no_ticket(self):
        response = self.sync(FakeEmailProvider())

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.count_tickets(), 0)

    def test_malformed_message_is_reported_without_ticket(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(), malformed=1)
        )

        response = self.sync(provider)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["skipped_malformed"], 1)
        self.assertEqual(response.json()["created"], 0)
        self.assertEqual(self.count_tickets(), 0)

    def test_persistence_failure_rolls_back_ticket_and_mapping(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )

        with patch.object(Session, "commit", side_effect=RuntimeError("failure")):
            response = self.sync(provider)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.count_tickets(), 0)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(EmailMessage)).all()), 0)

    def test_gmail_parser_extracts_plain_text_and_provider_identity(self):
        message = StandardEmailMessage()
        message["From"] = "王小明 <Customer@Example.com>"
        message["Subject"] = "帳號問題"
        message["Date"] = "Sun, 28 Sep 2026 11:00:00 +0800"
        message["Message-ID"] = "<customer-message@example.com>"
        message["References"] = "<earlier-message@example.com>"
        message.set_content("我無法登入帳號。")
        message.add_alternative("<p>我無法登入帳號。</p>", subtype="html")
        metadata = b"1 (X-GM-MSGID 12345 X-GM-THRID 67890 BODY[] {100})"

        parsed = GmailImapProvider._parse_message(message.as_bytes(), metadata)

        self.assertEqual(parsed.provider_message_id, "gmail:12345")
        self.assertEqual(parsed.provider_thread_id, "gmail:67890")
        self.assertEqual(parsed.sender_name, "王小明")
        self.assertEqual(parsed.sender_email, "customer@example.com")
        self.assertEqual(parsed.subject, "帳號問題")
        self.assertEqual(parsed.plain_text_body, "我無法登入帳號。")
        self.assertEqual(
            parsed.rfc_message_id,
            "<customer-message@example.com>",
        )
        self.assertEqual(
            parsed.references_header,
            "<earlier-message@example.com>",
        )

    def test_gmail_parser_rejects_html_only_message(self):
        message = StandardEmailMessage()
        message["From"] = "customer@example.com"
        message["Subject"] = "HTML only"
        message["Date"] = "Sun, 28 Sep 2026 11:00:00 +0800"
        message.set_content("<p>Unsupported body</p>", subtype="html")
        metadata = b"1 (X-GM-MSGID 12345 X-GM-THRID 67890 BODY[] {100})"

        with self.assertRaises(ValueError):
            GmailImapProvider._parse_message(message.as_bytes(), metadata)

    def test_new_email_commits_before_workflow_is_invoked(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )

        def assert_committed_before_workflow(**values):
            with Session(self.engine) as verification_session:
                ticket = verification_session.get(
                    Ticket,
                    values["ticket_id"],
                )
                mapping = verification_session.exec(
                    select(EmailMessage).where(
                        EmailMessage.ticket_id == values["ticket_id"]
                    )
                ).one_or_none()
            self.assertIsNotNone(ticket)
            self.assertIsNotNone(mapping)
            return workflow_result(values["ticket_id"])

        with (
            patch.object(
                main,
                "create_email_provider_from_environment",
                return_value=provider,
            ),
            patch.object(
                main,
                "run_ticket_ai_workflow",
                side_effect=assert_committed_before_workflow,
            ) as workflow,
        ):
            response = self.client.post("/email/inbound/sync?limit=5")

        self.assertEqual(response.status_code, 200)
        workflow.assert_called_once()
        self.assertEqual(
            response.json()["ai_workflows"][0]["ticket_id"],
            1,
        )

    def test_duplicate_email_does_not_rerun_ai_workflow(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )

        with (
            patch.object(
                main,
                "create_email_provider_from_environment",
                return_value=provider,
            ),
            patch.object(
                main,
                "run_ticket_ai_workflow",
                side_effect=lambda **values: workflow_result(
                    values["ticket_id"]
                ),
            ) as workflow,
        ):
            first = self.client.post("/email/inbound/sync?limit=5")
            second = self.client.post("/email/inbound/sync?limit=5")

        self.assertEqual(first.json()["created"], 1)
        self.assertEqual(second.json()["created"], 0)
        self.assertEqual(second.json()["skipped_duplicates"], 1)
        self.assertEqual(second.json()["ai_workflows"], [])
        workflow.assert_called_once()

    def test_unexpected_ai_exception_does_not_fail_committed_ingestion(self):
        provider = FakeEmailProvider(EmailFetchBatch(fetched=1, messages=(sample_email(),)))
        with (
            patch.object(main, "create_email_provider_from_environment", return_value=provider),
            patch.object(main, "execute_ai_workflow", side_effect=RuntimeError("secret-provider-body")) as workflow,
            patch.object(main, "send_email_reply_and_resolve") as send,
            self.assertLogs("ticket_copilot.operations", level="WARNING") as logs,
        ):
            response = self.client.post("/email/inbound/sync?limit=5")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created"], 1)
        self.assertEqual(response.json()["ai_workflows"][0]["reply"]["status"], "failed")
        workflow.assert_called_once()
        send.assert_not_called()
        self.assertNotIn("secret-provider-body", response.text)
        self.assertNotIn("secret-provider-body", " ".join(logs.output))
        self.assertIn("RuntimeError", " ".join(logs.output))
        with Session(self.engine) as session:
            ticket = session.get(Ticket, 1)
            self.assertEqual(ticket.status, "open")
            self.assertEqual(ticket.ai_suggested_reply, "")
            self.assertEqual(len(session.exec(select(EmailMessage)).all()), 1)
        reopened = self.client.get("/tickets")
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.json()[0]["id"], 1)

    def test_unexpected_ai_failure_does_not_skip_other_new_email_tickets(self):
        provider = FakeEmailProvider(EmailFetchBatch(fetched=2, messages=(
            sample_email(), sample_email(provider_message_id="gmail:1002", rfc_message_id="<second@example.com>"),
        )))
        with (
            patch.object(main, "create_email_provider_from_environment", return_value=provider),
            patch.object(main, "execute_ai_workflow", side_effect=[RuntimeError(), workflow_result(2)]) as workflow,
        ):
            response = self.client.post("/email/inbound/sync?limit=5")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created"], 2)
        self.assertEqual(workflow.call_count, 2)
        self.assertEqual([result["reply"]["status"] for result in response.json()["ai_workflows"]], ["failed", "succeeded"])
        self.assertEqual(self.count_tickets(), 2)

    def test_ai_failure_after_ingestion_preserves_ticket_and_mapping(self):
        provider = FakeEmailProvider(
            EmailFetchBatch(fetched=1, messages=(sample_email(),))
        )
        failed_workflow = TicketAiWorkflowResponse(
            ticket_id=1,
            analysis=TicketAiWorkflowStageResult(
                status="failed",
                detail="AI analysis is temporarily unavailable",
            ),
            retrieval=TicketAiWorkflowRetrievalResult(
                status="failed",
                detail="Semantic retrieval is temporarily unavailable",
            ),
            reply=TicketAiWorkflowStageResult(
                status="skipped",
                detail="Grounded reply requires persisted Knowledge",
            ),
        )

        with (
            patch.object(
                main,
                "create_email_provider_from_environment",
                return_value=provider,
            ),
            patch.object(
                main,
                "run_ticket_ai_workflow",
                return_value=failed_workflow,
            ),
        ):
            response = self.client.post("/email/inbound/sync?limit=5")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created"], 1)
        self.assertEqual(
            response.json()["ai_workflows"][0]["analysis"]["status"],
            "failed",
        )
        self.assertEqual(self.count_tickets(), 1)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(EmailMessage)).all()), 1)


if __name__ == "__main__":
    import unittest

    unittest.main()
