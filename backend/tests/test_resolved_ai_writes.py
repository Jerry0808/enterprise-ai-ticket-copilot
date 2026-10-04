from unittest.mock import Mock, patch

from sqlmodel import Session

import main
from models import Ticket
from services.llm_service import TicketAnalysis
from services.ticket_ai_workflow_service import (
    ResolvedTicketAiConflict, analyze_and_persist_ticket,
    generate_and_persist_reply, link_and_verify_knowledge,
)
from support import BackendTestCase


class ResolvedAiWriteTests(BackendTestCase):
    def test_resolved_api_actions_conflict_without_external_calls(self):
        ticket = self.create_ticket(status="resolved", final_response="Saved response")
        with patch.object(main, "analyze_ticket") as analyze, patch.object(main, "generate_suggested_reply") as reply, patch.object(main.semantic_retrieval_service, "retrieve") as retrieve:
            for action in ("ai-analysis", "ai-reply", "ai-workflow"):
                response = self.client.post(f"/tickets/{ticket.id}/{action}")
                self.assertEqual(response.status_code, 409, action)
            analyze.assert_not_called()
            reply.assert_not_called()
            retrieve.assert_not_called()
        self.assertEqual(self.get_ticket(ticket.id).final_response, "Saved response")

    def test_resolve_during_analysis_rejects_late_write(self):
        ticket = self.create_ticket(ai_summary="Original summary")
        def late_result(*args):
            with Session(self.engine) as other:
                current = other.get(Ticket, ticket.id)
                current.status = "resolved"
                current.final_response = "Manual final"
                other.add(current)
                other.commit()
            return TicketAnalysis(summary="Late summary", category="Refund", priority="High")
        with Session(self.engine) as session:
            with self.assertRaises(ResolvedTicketAiConflict):
                analyze_and_persist_ticket(session=session, ticket=session.get(Ticket, ticket.id), analyze=late_result)
        saved = self.get_ticket(ticket.id)
        self.assertEqual(saved.ai_summary, "Original summary")
        self.assertEqual(saved.final_response, "Manual final")

    def test_resolve_during_reply_rejects_late_write(self):
        ticket = self.create_ticket(ai_suggested_reply="Original draft")
        knowledge = self.add_knowledge(knowledge_id="KB-SAFE", category="Other")
        def late_result(**kwargs):
            with Session(self.engine) as other:
                current = other.get(Ticket, ticket.id)
                current.status = "resolved"
                other.add(current)
                other.commit()
            return "Late draft"
        with Session(self.engine) as session:
            with self.assertRaises(ResolvedTicketAiConflict):
                generate_and_persist_reply(session=session, ticket=session.get(Ticket, ticket.id), knowledge_entries=[knowledge], generate_reply=late_result)
        self.assertEqual(self.get_ticket(ticket.id).ai_suggested_reply, "Original draft")

    def test_resolved_service_blocks_generation_and_evidence(self):
        ticket = self.create_ticket(status="resolved")
        generate = Mock()
        with Session(self.engine) as session:
            with self.assertRaises(ResolvedTicketAiConflict):
                generate_and_persist_reply(session=session, ticket=session.get(Ticket, ticket.id), knowledge_entries=[], generate_reply=generate)
            with self.assertRaises(ResolvedTicketAiConflict):
                link_and_verify_knowledge(session=session, ticket_id=ticket.id, knowledge_ids=["KB-SAFE"])
        generate.assert_not_called()
