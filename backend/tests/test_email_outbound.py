from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

import main
from models import (
    EmailMessage,
    EmailOutboundDelivery,
    EmailThreadContext,
    Ticket,
)
from services.email_outbound_service import (
    EmailOutboundProviderError,
    EmailSubmissionUncertainError,
    EmailSubmissionReceipt,
    GmailSmtpProvider,
    OutboundEmail,
)
from support import BackendTestCase


SUBMITTED_AT = datetime(2026, 9, 29, 4, 30, tzinfo=timezone.utc)


class FakeSmtpProvider:
    sender_email = "support@example.com"

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.messages = []

    def submit(self, message):
        self.messages.append(message)
        if self.fail:
            raise EmailOutboundProviderError("SMTP unavailable")
        return EmailSubmissionReceipt(
            rfc_message_id=message.rfc_message_id,
            submitted_at=SUBMITTED_AT,
        )


class EmailOutboundTests(BackendTestCase):
    def test_acknowledgment_lost_is_uncertain_no_retry_or_resolve(self):
        from unittest.mock import Mock
        ticket = self.create_ticket()
        self.add_inbound_context(ticket.id)
        provider = Mock(sender_email="support@example.com")
        provider.submit.side_effect = EmailSubmissionUncertainError("synthetic ack lost")
        response = self.send(ticket.id, "Manual response", provider)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["outcome"], "uncertain")
        provider.submit.assert_called_once()
        self.assertEqual(self.get_ticket(ticket.id).status, "open")
        self.assertEqual(self.deliveries(), [])

    def test_smtp_transport_outcomes_and_cleanup(self):
        import smtplib
        from unittest.mock import Mock
        message = OutboundEmail(sender_email="support@example.com", recipient_email="customer@example.com", subject="Synthetic", plain_text_body="Synthetic", rfc_message_id="<synthetic@example.com>")
        provider = GmailSmtpProvider(username="support@example.com", app_password="fake")
        for error, expected in ((TimeoutError(), EmailSubmissionUncertainError), (smtplib.SMTPServerDisconnected(), EmailSubmissionUncertainError), (smtplib.SMTPDataError(550, b"rejected"), EmailOutboundProviderError)):
            with self.subTest(error=type(error).__name__):
                client = Mock()
                client.send_message.side_effect = error
                with patch("services.email_outbound_service.smtplib.SMTP_SSL", return_value=client), self.assertRaises(expected):
                    provider.submit(message)
                client.send_message.assert_called_once()
        client = Mock()
        client.send_message.return_value = {}
        client.close.side_effect = OSError("lost cleanup connection")
        with patch("services.email_outbound_service.smtplib.SMTP_SSL", return_value=client):
            receipt = provider.submit(message)
        self.assertEqual(receipt.rfc_message_id, message.rfc_message_id)
        client.send_message.assert_called_once()

    def test_invalid_origin_does_not_submit_email(self):
        ticket = self.create_ticket(ai_suggested_reply="AI text")
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()
        response = self.send(ticket.id, "different", provider, response_origin="ai_direct")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(provider.messages, [])

    def add_inbound_context(
        self,
        ticket_id: int,
        *,
        rfc_message_id: str = "<customer-message@example.com>",
    ) -> None:
        with Session(self.engine) as session:
            inbound = EmailMessage(
                ticket_id=ticket_id,
                provider_message_id=f"gmail:message-{ticket_id}",
                provider_thread_id=f"gmail:thread-{ticket_id}",
                direction="inbound",
                sender_email="customer@example.com",
                received_at=datetime(2026, 9, 29, 4, 0, tzinfo=timezone.utc),
            )
            session.add(inbound)
            session.flush()
            assert inbound.id is not None
            if rfc_message_id:
                session.add(
                    EmailThreadContext(
                        email_message_id=inbound.id,
                        rfc_message_id=rfc_message_id,
                        references_header="<older-message@example.com>",
                    )
                )
            session.commit()

    def send(
        self,
        ticket_id: int,
        final_response: str,
        provider: FakeSmtpProvider,
        response_origin=None,
    ):
        with patch.object(
            main,
            "create_email_outbound_provider_from_environment",
            return_value=provider,
        ):
            return self.client.post(
                f"/tickets/{ticket_id}/email/send-and-resolve",
                json={"final_response": final_response, "response_origin": response_origin},
            )

    def deliveries(self):
        with Session(self.engine) as session:
            return list(session.exec(select(EmailOutboundDelivery)).all())

    def test_successful_send_persists_evidence_then_resolves(self):
        ticket = self.create_ticket(subject="付款問題")
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "已由客服人工確認的回覆。", provider)

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["ticket"]["status"], "resolved")
        self.assertEqual(
            payload["ticket"]["final_response"],
            "已由客服人工確認的回覆。",
        )
        self.assertTrue(payload["ticket"]["email_delivery_submitted"])
        self.assertEqual(len(provider.messages), 1)
        message = provider.messages[0]
        self.assertEqual(message.recipient_email, "test@example.com")
        self.assertEqual(message.subject, "Re: 付款問題")
        self.assertEqual(message.plain_text_body, "已由客服人工確認的回覆。")
        self.assertEqual(
            message.in_reply_to,
            "<customer-message@example.com>",
        )
        self.assertIn(
            "<customer-message@example.com>",
            message.references_header,
        )

        deliveries = self.deliveries()
        self.assertEqual(len(deliveries), 1)
        self.assertEqual(deliveries[0].ticket_id, ticket.id)
        self.assertEqual(deliveries[0].direction, "outbound")
        self.assertEqual(deliveries[0].recipient_email, "test@example.com")
        self.assertEqual(
            deliveries[0].submitted_at.replace(tzinfo=timezone.utc),
            SUBMITTED_AT,
        )

    def test_smtp_failure_keeps_ticket_open_and_persists_no_delivery(self):
        ticket = self.create_ticket(ai_suggested_reply="AI draft")
        self.add_inbound_context(ticket.id)

        response = self.send(
            ticket.id,
            "Human-approved response",
            FakeSmtpProvider(fail=True),
        )

        self.assertEqual(response.status_code, 503)
        persisted = self.get_ticket(ticket.id)
        self.assertEqual(persisted.status, "open")
        self.assertEqual(persisted.final_response, "")
        self.assertEqual(persisted.ai_suggested_reply, "AI draft")
        self.assertEqual(self.deliveries(), [])

    def test_blank_final_response_is_rejected_without_smtp(self):
        ticket = self.create_ticket()
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "   ", provider)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(provider.messages, [])
        self.assertEqual(self.get_ticket(ticket.id).status, "open")

    def test_nonexistent_ticket_returns_not_found_without_smtp(self):
        provider = FakeSmtpProvider()

        response = self.send(999999, "Approved response", provider)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(provider.messages, [])

    def test_non_email_ticket_cannot_use_email_action(self):
        ticket = self.create_ticket(channel="web form")
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "Approved response", provider)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(provider.messages, [])
        self.assertEqual(self.get_ticket(ticket.id).status, "open")

    def test_already_resolved_ticket_cannot_send(self):
        ticket = self.create_ticket(
            status="resolved",
            final_response="Previous response",
        )
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "Second response", provider)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(provider.messages, [])

    def test_resolve_provenance_is_shared_with_email_action(self):
        cases = (
            ("", "Manual response", False, False),
            ("AI draft", "AI draft", True, False),
            ("AI draft", "Edited response", True, True),
        )
        for index, (
            ai_draft,
            final_response,
            used_ai,
            edited,
        ) in enumerate(cases, start=1):
            with self.subTest(index=index):
                ticket = self.create_ticket(
                    subject=f"Provenance {index}",
                    ai_suggested_reply=ai_draft,
                )
                self.add_inbound_context(
                    ticket.id,
                    rfc_message_id=f"<customer-{index}@example.com>",
                )

                response = self.send(
                    ticket.id,
                    final_response,
                    FakeSmtpProvider(),
                    response_origin="ai_edited" if edited else None,
                )

                self.assertEqual(response.status_code, 200)
                payload = response.json()["ticket"]
                self.assertEqual(payload["used_ai_suggestion"], used_ai)
                self.assertEqual(payload["was_human_edited"], edited)

    def test_missing_inbound_context_does_not_send(self):
        ticket = self.create_ticket()
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "Approved response", provider)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(provider.messages, [])
        self.assertEqual(self.get_ticket(ticket.id).status, "open")

    def test_repeated_request_does_not_send_twice(self):
        ticket = self.create_ticket()
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()

        first = self.send(ticket.id, "Approved response", provider)
        second = self.send(ticket.id, "Approved response", provider)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(len(provider.messages), 1)
        self.assertEqual(len(self.deliveries()), 1)

    def test_missing_rfc_context_sends_standalone_without_fake_thread_headers(self):
        ticket = self.create_ticket(subject="Standalone reply")
        self.add_inbound_context(ticket.id, rfc_message_id="")
        provider = FakeSmtpProvider()

        response = self.send(ticket.id, "Approved response", provider)

        self.assertEqual(response.status_code, 200)
        message = provider.messages[0]
        self.assertEqual(message.in_reply_to, "")
        self.assertEqual(message.references_header, "")
        delivery = self.deliveries()[0]
        self.assertEqual(delivery.in_reply_to, "")

    def test_get_tickets_reports_persisted_delivery_after_reload(self):
        ticket = self.create_ticket()
        self.add_inbound_context(ticket.id)
        self.send(ticket.id, "Approved response", FakeSmtpProvider())

        response = self.client.get("/tickets")

        self.assertEqual(response.status_code, 200)
        public_ticket = next(
            item for item in response.json() if item["id"] == ticket.id
        )
        self.assertTrue(public_ticket["email_delivery_submitted"])
        self.assertIsNotNone(public_ticket["email_delivery_submitted_at"])

    def test_post_send_database_failure_reports_uncertain_state(self):
        ticket = self.create_ticket()
        self.add_inbound_context(ticket.id)
        provider = FakeSmtpProvider()

        with patch.object(
            Session,
            "commit",
            side_effect=SQLAlchemyError("database unavailable"),
        ):
            response = self.send(ticket.id, "Approved response", provider)

        self.assertEqual(response.status_code, 500)
        self.assertIn("do not retry automatically", response.json()["detail"]["message"])
        self.assertEqual(response.json()["detail"]["outcome"], "accepted")
        self.assertEqual(len(provider.messages), 1)
        self.assertEqual(self.get_ticket(ticket.id).status, "open")
        self.assertEqual(self.deliveries(), [])


if __name__ == "__main__":
    import unittest

    unittest.main()
