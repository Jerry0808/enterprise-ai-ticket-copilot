from unittest.mock import patch

from support import BackendTestCase, main


class AiReplyTests(BackendTestCase):
    def test_reply_without_linked_knowledge_is_rejected(self):
        ticket = self.create_ticket()

        with patch.object(main, "generate_suggested_reply") as reply_mock:
            response = self.client.post(
                f"/tickets/{ticket.id}/ai-reply"
            )

        self.assertEqual(response.status_code, 400)
        reply_mock.assert_not_called()
        self.assertEqual(
            self.get_ticket(ticket.id).ai_suggested_reply,
            "",
        )

    def test_grounded_reply_is_persisted_with_mocked_ai(self):
        ticket = self.create_ticket(
            ai_summary="Existing structured summary",
            category="Payment",
            priority="high",
        )
        knowledge = self.add_knowledge(
            knowledge_id="TEST-GROUNDED",
            category="Payment",
            title="Grounding source",
            content="Use only verified support guidance.",
        )
        self.link_knowledge(ticket.id, knowledge.id)

        with patch.object(
            main,
            "generate_suggested_reply",
            return_value="Grounded reply draft",
        ) as reply_mock:
            response = self.client.post(
                f"/tickets/{ticket.id}/ai-reply"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["ai_suggested_reply"],
            "Grounded reply draft",
        )
        self.assertEqual(
            self.get_ticket(ticket.id).ai_suggested_reply,
            "Grounded reply draft",
        )
        reply_mock.assert_called_once()

    def test_reply_for_missing_ticket_returns_not_found(self):
        with patch.object(main, "generate_suggested_reply") as reply_mock:
            response = self.client.post(
                "/tickets/999999/ai-reply"
            )

        self.assertEqual(response.status_code, 404)
        reply_mock.assert_not_called()

    def test_external_reply_failure_preserves_ticket_and_knowledge(self):
        ticket = self.create_ticket(
            ai_summary="Existing structured summary",
            category="Payment",
        )
        knowledge = self.add_knowledge(
            knowledge_id="TEST-FAILURE",
            category="Payment",
        )
        self.link_knowledge(ticket.id, knowledge.id)

        with patch.object(
            main,
            "generate_suggested_reply",
            side_effect=RuntimeError("upstream unavailable"),
        ):
            response = self.client.post(
                f"/tickets/{ticket.id}/ai-reply"
            )

        self.assertGreaterEqual(response.status_code, 500)
        self.assertLess(response.status_code, 600)
        self.assertEqual(
            self.get_ticket(ticket.id).ai_suggested_reply,
            "",
        )
        linked_response = self.client.get(
            f"/tickets/{ticket.id}/knowledge"
        )
        self.assertEqual(linked_response.status_code, 200)
        self.assertEqual(
            [entry["id"] for entry in linked_response.json()],
            [knowledge.id],
        )
