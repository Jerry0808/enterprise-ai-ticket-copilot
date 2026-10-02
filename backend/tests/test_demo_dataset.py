import contextlib
import io
import unittest
from unittest.mock import patch

from sqlmodel import Session, SQLModel, create_engine, select

from models import EmailMessage, EmailOutboundDelivery, EmailThreadContext, KnowledgeEntry, Ticket, TicketKnowledge
import seed_demo_dataset as demo


class DemoDatasetTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_explicit_local_demo_postgres_required(self):
        allowed = demo.validate_demo_url("postgresql+psycopg://localhost/ticket_copilot_demo")
        self.assertEqual(allowed.database, "ticket_copilot_demo")
        for url in (None, "sqlite:///relay.db", "postgresql://localhost/ticket_copilot_dev",
                    "postgresql://remote.example.com/ticket_copilot_demo", "not a URL"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                demo.validate_demo_url(url)

    def test_main_never_falls_back_to_database_url(self):
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://localhost/ticket_copilot_dev"}, clear=True), \
             patch.object(demo, "create_database_engine") as create, \
             contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(demo.main(), 1)
            create.assert_not_called()

    def test_five_inputs_idempotent_without_fabricated_workflow(self):
        with Session(self.engine) as session:
            self.assertEqual(demo.seed_ticket_inputs(session), (5, 0))
            self.assertEqual(demo.seed_ticket_inputs(session), (0, 5))
            tickets = session.exec(select(Ticket)).all()
            self.assertEqual(len(tickets), 5)
            for ticket in tickets:
                self.assertEqual(ticket.status, "open")
                self.assertEqual(ticket.category, "Other")
                self.assertEqual((ticket.ai_summary, ticket.ai_suggested_reply, ticket.final_response), ("", "", ""))
                self.assertFalse(ticket.used_ai_suggestion or ticket.was_human_edited)
                self.assertTrue(ticket.customer_email.endswith("@example.com"))
                self.assertFalse(any(char.isdigit() for char in ticket.description))
                self.assertFalse(any(word in ticket.subject for word in ("TEST", "E2E", "PII", "Demo", "RAG")))
            for model in (TicketKnowledge, EmailMessage, EmailThreadContext, EmailOutboundDelivery):
                self.assertEqual(session.exec(select(model)).all(), [])

    def test_rerun_preserves_later_human_or_ai_work(self):
        with Session(self.engine) as session:
            demo.seed_ticket_inputs(session)
            ticket = session.exec(select(Ticket)).first()
            ticket.ai_summary = "Later enrichment"
            session.add(ticket)
            session.commit()
            demo.seed_ticket_inputs(session)
            session.refresh(ticket)
            self.assertEqual(ticket.ai_summary, "Later enrichment")

    def test_foreign_existing_ticket_refused_without_changes(self):
        with Session(self.engine) as session:
            session.add(Ticket(subject="Existing owner data", description="Keep", channel="email"))
            session.commit()
        with self.assertRaises(ValueError):
            demo.inspect_existing_demo(self.engine)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(Ticket)).all()), 1)

    def test_canonical_knowledge_reused_and_target_restored(self):
        original = demo.seed_knowledge.engine
        with contextlib.redirect_stdout(io.StringIO()), demo.canonical_seed_target(self.engine):
            demo.seed_knowledge.seed_knowledge()
            demo.seed_knowledge.seed_knowledge()
        self.assertIs(demo.seed_knowledge.engine, original)
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(KnowledgeEntry)).all()), 30)

    def test_full_tool_runs_without_ai_or_email_side_effects(self):
        with patch.dict("os.environ", {"DEMO_DATABASE_URL": "postgresql+psycopg://localhost/ticket_copilot_demo"}), \
             patch.object(demo, "create_database_engine", return_value=self.engine), \
             patch("services.llm_service.analyze_ticket") as analyze, \
             patch("services.llm_service.generate_suggested_reply") as reply, \
             patch("services.ticket_ai_workflow_service.run_ticket_ai_workflow") as workflow, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(demo.main(), 0)
            self.assertIn("Created: 5", output.getvalue())
            analyze.assert_not_called()
            reply.assert_not_called()
            workflow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
