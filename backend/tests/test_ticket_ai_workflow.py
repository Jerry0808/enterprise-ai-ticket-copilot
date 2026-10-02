from types import SimpleNamespace
from unittest.mock import patch

from sqlmodel import Session, select

from models import TicketKnowledge
from services.semantic_retrieval_service import (
    EmbeddingServiceError,
    RankedKnowledge,
)
from services.ticket_ai_workflow_service import KnowledgePersistenceError
from support import BackendTestCase, main


class TicketAiWorkflowTests(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.ticket = self.create_ticket()
        self.knowledge = [
            self.add_knowledge(
                knowledge_id=f"KB-WORKFLOW-{index}",
                category="Technical" if index == 1 else "Payment",
                title=f"Workflow source {index}",
                content=f"Verified workflow guidance {index}.",
            )
            for index in range(1, 4)
        ]

    def ranked_knowledge(self):
        return [
            RankedKnowledge(
                knowledge=knowledge,
                similarity=1.0 - (index * 0.1),
            )
            for index, knowledge in enumerate(self.knowledge)
        ]

    @staticmethod
    def analysis():
        return SimpleNamespace(
            summary="Persisted workflow analysis",
            category="Payment",
            priority="High",
        )

    def run_workflow(self, **patches):
        analysis = patches.get("analysis", self.analysis())
        retrieval = patches.get("retrieval", self.ranked_knowledge())
        reply = patches.get("reply", "Persisted grounded draft")

        with (
            patch.object(main, "analyze_ticket", return_value=analysis),
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
                return_value=retrieval,
            ),
            patch.object(
                main,
                "generate_suggested_reply",
                return_value=reply,
            ),
        ):
            return self.client.post(
                f"/tickets/{self.ticket.id}/ai-workflow"
            )

    def test_successful_existing_ticket_workflow_persists_all_stages(self):
        response = self.run_workflow()

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis"]["status"], "succeeded")
        self.assertEqual(payload["retrieval"]["status"], "succeeded")
        self.assertEqual(
            payload["retrieval"]["knowledge_ids"],
            [knowledge.id for knowledge in self.knowledge],
        )
        self.assertEqual(payload["reply"]["status"], "succeeded")

        persisted = self.get_ticket(self.ticket.id)
        self.assertEqual(persisted.ai_summary, "Persisted workflow analysis")
        self.assertEqual(persisted.category, "Payment")
        self.assertEqual(persisted.priority, "high")
        self.assertEqual(
            persisted.ai_suggested_reply,
            "Persisted grounded draft",
        )
        self.assertEqual(persisted.status, "open")

    def test_missing_ticket_returns_not_found(self):
        with (
            patch.object(main, "analyze_ticket") as analysis,
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
            ) as retrieval,
            patch.object(main, "generate_suggested_reply") as reply,
        ):
            response = self.client.post("/tickets/999999/ai-workflow")

        self.assertEqual(response.status_code, 404)
        analysis.assert_not_called()
        retrieval.assert_not_called()
        reply.assert_not_called()

    def test_analysis_failure_does_not_block_retrieval_and_reply(self):
        with (
            patch.object(
                main,
                "analyze_ticket",
                side_effect=RuntimeError("analysis unavailable"),
            ),
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
                return_value=self.ranked_knowledge(),
            ) as retrieval,
            patch.object(
                main,
                "generate_suggested_reply",
                return_value="Grounded without analysis",
            ) as reply,
        ):
            response = self.client.post(
                f"/tickets/{self.ticket.id}/ai-workflow"
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis"]["status"], "failed")
        self.assertEqual(payload["retrieval"]["status"], "succeeded")
        self.assertEqual(payload["reply"]["status"], "succeeded")
        retrieval.assert_called_once()
        reply.assert_called_once()
        persisted = self.get_ticket(self.ticket.id)
        self.assertEqual(persisted.ai_summary, "")
        self.assertEqual(persisted.ai_suggested_reply, "Grounded without analysis")

    def test_retrieval_failure_creates_no_links_or_reply(self):
        with (
            patch.object(main, "analyze_ticket", return_value=self.analysis()),
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
                side_effect=EmbeddingServiceError("embedding unavailable"),
            ),
            patch.object(main, "generate_suggested_reply") as reply,
        ):
            response = self.client.post(
                f"/tickets/{self.ticket.id}/ai-workflow"
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["retrieval"]["status"], "failed")
        self.assertEqual(payload["retrieval"]["knowledge_ids"], [])
        self.assertEqual(payload["reply"]["status"], "skipped")
        reply.assert_not_called()
        with Session(self.engine) as session:
            links = session.exec(select(TicketKnowledge)).all()
        self.assertEqual(links, [])
        self.assertEqual(self.get_ticket(self.ticket.id).ai_suggested_reply, "")

    def test_link_failure_stops_grounded_reply(self):
        with (
            patch.object(main, "analyze_ticket", return_value=self.analysis()),
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
                return_value=self.ranked_knowledge(),
            ),
            patch(
                "services.ticket_ai_workflow_service.link_and_verify_knowledge",
                side_effect=KnowledgePersistenceError("database unavailable"),
            ),
            patch.object(main, "generate_suggested_reply") as reply,
        ):
            response = self.client.post(
                f"/tickets/{self.ticket.id}/ai-workflow"
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["retrieval"]["status"], "failed")
        self.assertEqual(payload["reply"]["status"], "skipped")
        reply.assert_not_called()

    def test_reply_failure_preserves_links_and_open_ticket(self):
        with (
            patch.object(main, "analyze_ticket", return_value=self.analysis()),
            patch.object(
                main.semantic_retrieval_service,
                "retrieve",
                return_value=self.ranked_knowledge(),
            ),
            patch.object(
                main,
                "generate_suggested_reply",
                side_effect=RuntimeError("reply unavailable"),
            ),
        ):
            response = self.client.post(
                f"/tickets/{self.ticket.id}/ai-workflow"
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["retrieval"]["status"], "succeeded")
        self.assertEqual(payload["reply"]["status"], "failed")
        self.assertEqual(self.get_ticket(self.ticket.id).status, "open")
        with Session(self.engine) as session:
            links = session.exec(
                select(TicketKnowledge).where(
                    TicketKnowledge.ticket_id == self.ticket.id
                )
            ).all()
        self.assertEqual(len(links), 3)

    def test_rerun_does_not_duplicate_ticket_or_knowledge_links(self):
        first = self.run_workflow(reply="First grounded draft")
        second = self.run_workflow(reply="Regenerated grounded draft")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.count_tickets(), 1)
        with Session(self.engine) as session:
            links = session.exec(
                select(TicketKnowledge).where(
                    TicketKnowledge.ticket_id == self.ticket.id
                )
            ).all()
        self.assertEqual(len(links), 3)
        self.assertEqual(
            self.get_ticket(self.ticket.id).ai_suggested_reply,
            "Regenerated grounded draft",
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
