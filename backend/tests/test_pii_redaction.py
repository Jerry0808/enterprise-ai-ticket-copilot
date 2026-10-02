from types import SimpleNamespace
from unittest.mock import patch

from services.pii_redaction_service import (
    PiiRedactionError,
    PiiRedactionService,
)
from services.semantic_retrieval_service import RankedKnowledge
from support import BackendTestCase, main


class PiiRedactionServiceTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.pii = PiiRedactionService()

    def redact(self, text: str):
        return self.pii.redact_text(text)

    def test_email_address_uses_typed_placeholder(self):
        result = self.redact("請寄到 customer@example.com")

        self.assertEqual(result.redacted_text, "請寄到 [EMAIL_1]")
        self.assertEqual(
            result.placeholder_mapping["[EMAIL_1]"],
            "customer@example.com",
        )

    def test_taiwan_mobile_uses_typed_placeholder(self):
        result = self.redact("請聯絡 0912-345-678")

        self.assertEqual(result.redacted_text, "請聯絡 [PHONE_1]")

    def test_taiwan_international_mobile_uses_typed_placeholder(self):
        result = self.redact("電話是 +886 912 345 678")

        self.assertEqual(result.redacted_text, "電話是 [PHONE_1]")

    def test_valid_taiwan_national_id_requires_checksum(self):
        result = self.redact("測試身分證 A123456789")

        self.assertEqual(result.redacted_text, "測試身分證 [TW_ID_1]")

    def test_invalid_taiwan_national_id_checksum_is_not_redacted(self):
        result = self.redact("一般字串 A123456788")

        self.assertEqual(result.redacted_text, "一般字串 A123456788")
        self.assertEqual(result.detected_entities, ())

    def test_valid_credit_card_candidate_requires_luhn(self):
        result = self.redact("測試卡號 4111 1111 1111 1111")

        self.assertEqual(
            result.redacted_text,
            "測試卡號 [CREDIT_CARD_1]",
        )

    def test_invalid_long_number_is_not_redacted_as_credit_card(self):
        result = self.redact("追蹤號碼 4111 1111 1111 1112")

        self.assertEqual(
            result.redacted_text,
            "追蹤號碼 4111 1111 1111 1112",
        )
        self.assertEqual(result.detected_entities, ())

    def test_multiple_phone_placeholders_are_stable_across_ticket_fields(self):
        result = self.pii.redact_ticket_text(
            subject="第一支 0912-345-678",
            description="第二支 +886 923 456 789",
        )

        self.assertEqual(result.redacted_subject, "第一支 [PHONE_1]")
        self.assertEqual(result.redacted_description, "第二支 [PHONE_2]")

    def test_normal_business_identifiers_are_not_over_redacted(self):
        text = "工單 TK-0038，知識 KB-PAY-003，訂單 ORDER-20260929"
        result = self.redact(text)

        self.assertEqual(result.redacted_text, text)
        self.assertEqual(result.detected_entities, ())

    def test_safe_rehydration_restores_email_and_phone_only(self):
        result = self.redact(
            "Email customer@example.com，電話 0912-345-678，"
            "身分證 A123456789，卡號 4111 1111 1111 1111"
        )

        draft = result.rehydrate_safe(
            "聯絡 [EMAIL_1] 或 [PHONE_1]；"
            "敏感資訊 [TW_ID_1] / [CREDIT_CARD_1]。"
        )

        self.assertIn("customer@example.com", draft)
        self.assertIn("0912-345-678", draft)
        self.assertIn("[TW_ID_1]", draft)
        self.assertIn("[CREDIT_CARD_1]", draft)
        self.assertNotIn("A123456789", draft)
        self.assertNotIn("4111 1111 1111 1111", draft)


class PiiExternalAiBoundaryTests(BackendTestCase):
    SUBJECT = "請聯絡 customer@example.com"
    DESCRIPTION = (
        "電話 0912-345-678，身分證 A123456789，"
        "測試卡號 4111 1111 1111 1111。"
    )

    def create_pii_ticket(self, **kwargs):
        return self.create_ticket(
            subject=self.SUBJECT,
            description=self.DESCRIPTION,
            **kwargs,
        )

    def test_ai_analysis_boundary_receives_only_redacted_ticket_text(self):
        ticket = self.create_pii_ticket()
        analysis = SimpleNamespace(
            summary="付款問題摘要",
            category="Payment",
            priority="High",
        )

        with patch.object(
            main,
            "analyze_ticket",
            return_value=analysis,
        ) as analyze:
            response = self.client.post(f"/tickets/{ticket.id}/ai-analysis")

        self.assertEqual(response.status_code, 200)
        subject, description = analyze.call_args.args
        self.assertEqual(subject, "請聯絡 [EMAIL_1]")
        self.assertIn("[PHONE_1]", description)
        self.assertIn("[TW_ID_1]", description)
        self.assertIn("[CREDIT_CARD_1]", description)
        self.assertNotIn("customer@example.com", subject)
        self.assertNotIn("0912-345-678", description)

    def test_embedding_boundary_receives_only_redacted_query(self):
        ticket = self.create_pii_ticket()
        knowledge = self.add_knowledge(
            knowledge_id="KB-PII-EMBED",
            category="Payment",
        )
        ranked = [RankedKnowledge(knowledge=knowledge, similarity=0.9)]

        with patch.object(
            main.semantic_retrieval_service,
            "retrieve",
            return_value=ranked,
        ) as retrieve:
            response = self.client.post(
                f"/tickets/{ticket.id}/knowledge/retrieve"
            )

        self.assertEqual(response.status_code, 200)
        call = retrieve.call_args.kwargs
        self.assertEqual(call["subject"], "請聯絡 [EMAIL_1]")
        self.assertIn("[PHONE_1]", call["description"])
        self.assertNotIn("customer@example.com", call["subject"])
        self.assertNotIn("4111 1111 1111 1111", call["description"])

    def test_grounded_reply_boundary_and_controlled_rehydration(self):
        ticket = self.create_pii_ticket(
            ai_summary="付款問題摘要",
            category="Payment",
            priority="high",
        )
        knowledge = self.add_knowledge(
            knowledge_id="KB-PII-REPLY",
            category="Payment",
        )
        self.link_knowledge(ticket.id, knowledge.id)
        redacted_draft = (
            "我們會以 [EMAIL_1] 或 [PHONE_1] 聯絡。"
            "請勿傳送 [TW_ID_1] 或 [CREDIT_CARD_1]。"
        )

        with patch.object(
            main,
            "generate_suggested_reply",
            return_value=redacted_draft,
        ) as generate:
            response = self.client.post(f"/tickets/{ticket.id}/ai-reply")

        self.assertEqual(response.status_code, 200)
        call = generate.call_args.kwargs
        self.assertEqual(call["subject"], "請聯絡 [EMAIL_1]")
        self.assertNotIn("customer@example.com", call["subject"])
        self.assertNotIn("0912-345-678", call["description"])
        persisted_draft = response.json()["ai_suggested_reply"]
        self.assertIn("customer@example.com", persisted_draft)
        self.assertIn("0912-345-678", persisted_draft)
        self.assertIn("[TW_ID_1]", persisted_draft)
        self.assertIn("[CREDIT_CARD_1]", persisted_draft)

    def test_guard_failure_blocks_all_external_ai_boundaries(self):
        ticket = self.create_pii_ticket()

        with (
            patch.object(
                main,
                "analyze_ticket",
            ) as analyze,
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
            ) as retrieve,
            patch.object(
                main,
                "generate_suggested_reply",
            ) as reply,
            patch(
                "services.ticket_ai_workflow_service."
                "pii_redaction_service.redact_ticket_text",
                side_effect=PiiRedactionError("local guard unavailable"),
            ),
        ):
            response = self.client.post(f"/tickets/{ticket.id}/ai-workflow")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis"]["status"], "failed")
        self.assertEqual(payload["retrieval"]["status"], "failed")
        self.assertEqual(payload["reply"]["status"], "skipped")
        analyze.assert_not_called()
        retrieve.assert_not_called()
        reply.assert_not_called()
        persisted = self.get_ticket(ticket.id)
        self.assertEqual(persisted.status, "open")
        self.assertEqual(persisted.ai_summary, "")
        self.assertEqual(persisted.ai_suggested_reply, "")


if __name__ == "__main__":
    import unittest

    unittest.main()
