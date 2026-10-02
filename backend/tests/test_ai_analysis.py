from types import SimpleNamespace
from unittest.mock import patch

from support import BackendTestCase, main


class AiAnalysisTests(BackendTestCase):
    def test_successful_analysis_persists_structured_result(self):
        ticket = self.create_ticket()
        analysis = SimpleNamespace(
            summary="Structured test summary",
            category="Technical",
            priority="High",
        )

        with patch.object(main, "analyze_ticket", return_value=analysis):
            response = self.client.post(
                f"/tickets/{ticket.id}/ai-analysis"
            )

        self.assertEqual(response.status_code, 200)
        analyzed = response.json()
        self.assertEqual(analyzed["ai_summary"], analysis.summary)
        self.assertEqual(analyzed["category"], analysis.category)
        self.assertEqual(analyzed["priority"], "high")

        persisted = self.get_ticket(ticket.id)
        self.assertEqual(persisted.ai_summary, analysis.summary)
        self.assertEqual(persisted.category, analysis.category)
        self.assertEqual(persisted.priority, "high")

    def test_analysis_for_missing_ticket_returns_not_found(self):
        with patch.object(main, "analyze_ticket") as analyze_mock:
            response = self.client.post(
                "/tickets/999999/ai-analysis"
            )

        self.assertEqual(response.status_code, 404)
        analyze_mock.assert_not_called()

    def test_external_analysis_failure_preserves_ticket(self):
        ticket = self.create_ticket()

        with patch.object(
            main,
            "analyze_ticket",
            side_effect=RuntimeError("upstream unavailable"),
        ):
            response = self.client.post(
                f"/tickets/{ticket.id}/ai-analysis"
            )

        self.assertGreaterEqual(response.status_code, 500)
        self.assertLess(response.status_code, 600)
        persisted = self.get_ticket(ticket.id)
        self.assertEqual(persisted.status, "open")
        self.assertEqual(persisted.ai_summary, "")
        self.assertEqual(persisted.category, "Other")
        self.assertEqual(persisted.priority, "medium")
