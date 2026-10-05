import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from httpx import ConnectError
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from services.operation_logging import LOGGER_NAME, safe_error_type, safe_exception_metadata
from services.email_inbound_service import EmailFetchBatch, sync_inbound_email
from services.email_outbound_service import EmailOutboundProviderError, NonEmailTicketError, send_email_reply_and_resolve
from services.pii_redaction_service import PiiRedactionError
from services.semantic_retrieval_service import EmbeddingServiceError, RankedKnowledge
from services.ticket_ai_workflow_service import run_ticket_ai_workflow
from models import EmailMessage
from support import BackendTestCase
from test_email_inbound import sample_email
from test_email_outbound import FakeSmtpProvider


class OperationLoggingTests(BackendTestCase):
    def test_exception_diagnostics_keep_only_types_and_numeric_status(self):
        class SyntheticProviderError(Exception):
            code = 503

        provider = SyntheticProviderError("FAKE_KEY_SENTINEL private content")
        wrapper = RuntimeError("PRIVATE_EXCEPTION_SENTINEL")
        wrapper.__cause__ = provider
        self.assertEqual(safe_exception_metadata(wrapper), {
            "exception_class": "RuntimeError", "cause_class": "SyntheticProviderError", "http_status": 503,
        })
        provider.code = "FAKE_KEY_SENTINEL"
        self.assertNotIn("http_status", safe_exception_metadata(provider))

    def setUp(self):
        super().setUp()
        self.ticket = self.create_ticket(subject="PRIVATE_SUBJECT_SENTINEL",
                                         description="PRIVATE_BODY_SENTINEL",
                                         customer_email="private-sentinel@example.invalid")
        self.knowledge = self.add_knowledge(knowledge_id="TEST-LOG", category="Payment",
                                           content="PRIVATE_KNOWLEDGE_SENTINEL")
        self.analysis = Mock(return_value=SimpleNamespace(summary="PRIVATE_SUMMARY_SENTINEL",
                                                        category="Payment", priority="Medium"))
        self.retrieval = Mock()
        self.retrieval.retrieve.return_value = [RankedKnowledge(self.knowledge, 0.9)]
        self.reply = Mock(return_value="PRIVATE_REPLY_SENTINEL")

    def run_logged(self):
        with self.assertLogs(LOGGER_NAME, level="INFO") as captured:
            with Session(self.engine) as session:
                result = run_ticket_ai_workflow(session=session, ticket_id=self.ticket.id,
                                               analyze=self.analysis, retrieval_service=self.retrieval,
                                               generate_reply=self.reply)
        records = [json.loads(record.getMessage()) for record in captured.records]
        for record in records:
            self.assertEqual(record["ticket_id"], self.ticket.id)
            self.assertIsInstance(record["elapsed_ms"], int)
            self.assertGreaterEqual(record["elapsed_ms"], 0)
        return result, records, captured

    def test_success_has_stage_status_latency_and_actual_retrieval_count(self):
        result, records, captured = self.run_logged()
        by_stage = {record["stage"]: record for record in records}
        for stage in ("ai_analysis", "retrieval", "grounded_reply"):
            self.assertEqual(by_stage[stage]["status"], "succeeded")
        self.assertEqual(by_stage["retrieval"]["result_count"], 1)
        self.assertEqual(by_stage["ai_workflow"]["status"], "completed")
        self.assertEqual(result.reply.status, "succeeded")
        self.assertTrue(all(record.levelname == "INFO" for record in captured.records))

    def test_reply_connect_failure_is_safe_and_workflow_is_partial(self):
        self.reply.side_effect = ConnectError("PRIVATE_EXCEPTION_PAYLOAD_SENTINEL")
        result, records, captured = self.run_logged()
        reply = next(record for record in records if record["stage"] == "grounded_reply")
        self.assertEqual(reply["status"], "failed")
        self.assertEqual(reply["error_type"], "connect_error")
        workflow = records[-1]
        self.assertEqual(workflow["status"], "partial_failure")
        self.assertEqual(workflow["analysis_status"], "succeeded")
        self.assertEqual(workflow["retrieval_status"], "succeeded")
        self.assertEqual(workflow["reply_status"], "failed")
        self.assertEqual(result.reply.status, "failed")
        self.assertEqual(self.get_ticket(self.ticket.id).status, "open")
        self.assertTrue(any(record.levelname == "WARNING" for record in captured.records))
        self.assertTrue(all(record.exc_info is None for record in captured.records))

    def test_analysis_failure_continues_retrieval_and_reply(self):
        self.analysis.side_effect = RuntimeError("PRIVATE_EXCEPTION_SENTINEL")
        result, records, _ = self.run_logged()
        self.assertEqual(result.analysis.status, "failed")
        self.assertEqual(result.reply.status, "succeeded")
        self.assertEqual(records[-1]["status"], "partial_failure")
        self.retrieval.retrieve.assert_called_once()
        self.reply.assert_called_once()

    def test_retrieval_failure_records_skipped_reply_without_calling_it(self):
        error = EmbeddingServiceError("PRIVATE_EMBEDDING_SENTINEL")
        error.__cause__ = ConnectError("PRIVATE_CONNECTION_SENTINEL")
        self.retrieval.retrieve.side_effect = error
        result, records, _ = self.run_logged()
        retrieval = next(record for record in records if record["stage"] == "retrieval")
        self.assertEqual(retrieval["error_type"], "connect_error")
        skipped = next(record for record in records if record["stage"] == "grounded_reply")
        self.assertEqual(skipped["status"], "skipped")
        self.assertEqual(skipped["elapsed_ms"], 0)
        self.assertEqual(result.reply.status, "skipped")
        self.reply.assert_not_called()

    def test_logs_exclude_text_email_and_environment_secrets_even_on_failure(self):
        secret = "FAKE_KEY_SENTINEL"
        database_url = "postgresql://fake:FAKE_PASSWORD_SENTINEL@invalid/database"
        self.reply.side_effect = ConnectError(secret + database_url + self.ticket.customer_email)
        with patch.dict("os.environ", {"GEMINI_API_KEY": secret, "DATABASE_URL": database_url}):
            _, _, captured = self.run_logged()
        output = "\n".join(captured.output)
        for forbidden in (self.ticket.subject, self.ticket.description, self.ticket.customer_name,
                          self.ticket.customer_email, self.knowledge.content, secret, database_url,
                          "PRIVATE_SUMMARY_SENTINEL", "PRIVATE_REPLY_SENTINEL"):
            self.assertNotIn(forbidden, output)

    def test_privacy_failure_is_closed_and_reported(self):
        with patch("services.ticket_ai_workflow_service.pii_redaction_service.redact_ticket_text",
                   side_effect=PiiRedactionError("PRIVATE_MAPPING_SENTINEL")):
            result, records, _ = self.run_logged()
        self.assertEqual(records[0]["stage"], "pii_guard")
        self.assertEqual(records[0]["error_type"], "pii_guard_error")
        self.assertEqual(records[-1]["status"], "partial_failure")
        self.assertEqual(result.reply.status, "skipped")
        self.analysis.assert_not_called()
        self.retrieval.retrieve.assert_not_called()
        self.reply.assert_not_called()

    def test_empty_knowledge_is_zero_and_workflow_is_not_completed(self):
        self.retrieval.retrieve.return_value = []
        _, records, _ = self.run_logged()
        retrieval = next(record for record in records if record["stage"] == "retrieval")
        self.assertEqual(retrieval["result_count"], 0)
        self.assertEqual(records[-1]["status"], "incomplete")
        self.reply.assert_not_called()

    def test_safe_error_classification_never_needs_exception_message(self):
        class Unavailable(Exception):
            code = 503

            def __str__(self):
                raise AssertionError("Exception text must not be accessed")

        self.assertEqual(safe_error_type(Unavailable(), "grounded_reply"), "provider_unavailable")
        self.assertEqual(safe_error_type(TimeoutError(), "ai_analysis"), "timeout_error")
        self.assertEqual(safe_error_type(NonEmailTicketError(1), "email_outbound_send"), "validation_error")

    def test_link_persistence_failure_is_visible_and_reply_is_skipped(self):
        with patch("services.ticket_ai_workflow_service.Session.commit",
                   side_effect=SQLAlchemyError("PRIVATE_DATABASE_SENTINEL")):
            # Analysis commit fails first, then the link commit; business handling
            # still preserves the existing partial-failure contract.
            result, records, _ = self.run_logged()
        self.assertEqual(result.reply.status, "skipped")
        linking = next(record for record in records if record["stage"] == "knowledge_linking")
        self.assertEqual(linking["error_type"], "persistence_error")
        self.assertEqual(records[-1]["status"], "partial_failure")
        self.reply.assert_not_called()

    def test_inbound_counts_are_truthful_without_email_content(self):
        provider = Mock()
        provider.fetch_messages.return_value = EmailFetchBatch(fetched=2, messages=(sample_email(),), malformed=1)
        with self.assertLogs(LOGGER_NAME, level="INFO") as captured:
            with Session(self.engine) as session:
                first = sync_inbound_email(session=session, provider=provider, limit=10)
                second = sync_inbound_email(session=session, provider=provider, limit=10)
        records = [json.loads(record.getMessage()) for record in captured.records]
        self.assertEqual(records[0]["created_count"], first.created)
        self.assertEqual(records[1]["duplicate_count"], second.skipped_duplicates)
        self.assertEqual(records[1]["duplicate_count"], 1)
        self.assertEqual(records[0]["fetched_count"], 2)
        self.assertEqual(records[0]["malformed_count"], 1)
        self.assertNotIn(sample_email().sender_email, "\n".join(captured.output))
        self.assertNotIn(sample_email().plain_text_body, "\n".join(captured.output))

    def test_mocked_smtp_failure_and_acceptance_do_not_claim_delivery(self):
        with Session(self.engine) as session:
            session.add(EmailMessage(ticket_id=self.ticket.id, provider_message_id="TEST-LOG-MESSAGE",
                                     provider_thread_id="TEST-LOG-THREAD", direction="inbound",
                                     sender_email=self.ticket.customer_email,
                                     received_at=datetime.now(timezone.utc)))
            session.commit()
            with self.assertLogs(LOGGER_NAME, level="INFO") as captured:
                with self.assertRaises(EmailOutboundProviderError):
                    send_email_reply_and_resolve(session=session, ticket_id=self.ticket.id,
                                                 final_response="PRIVATE_FINAL_SENTINEL",
                                                 provider=FakeSmtpProvider(fail=True))
                send_email_reply_and_resolve(session=session, ticket_id=self.ticket.id,
                                             final_response="PRIVATE_FINAL_SENTINEL",
                                             provider=FakeSmtpProvider())
        records = [json.loads(record.getMessage()) for record in captured.records]
        self.assertEqual(records[0]["error_type"], "smtp_error")
        self.assertNotIn("smtp_submission", records[0])
        self.assertEqual(records[1]["smtp_submission"], "accepted")
        self.assertNotIn("delivered", "\n".join(captured.output))
        self.assertNotIn(self.ticket.customer_email, "\n".join(captured.output))
        self.assertNotIn("PRIVATE_FINAL_SENTINEL", "\n".join(captured.output))
