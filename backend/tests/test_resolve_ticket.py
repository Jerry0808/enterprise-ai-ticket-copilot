from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from models import Ticket  # noqa: E402


class ResolveTicketTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_directory.name) / "resolve-test.db"
        self.engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False},
        )
        SQLModel.metadata.create_all(self.engine)

        def get_test_session():
            with Session(self.engine) as session:
                yield session

        main.app.dependency_overrides[main.get_session] = get_test_session
        self.create_tables_patch = patch.object(
            main,
            "create_db_and_tables",
        )
        self.seed_knowledge_patch = patch.object(
            main,
            "seed_knowledge",
        )
        self.create_tables_patch.start()
        self.seed_knowledge_patch.start()

        self.client_context = TestClient(main.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        main.app.dependency_overrides.clear()
        self.seed_knowledge_patch.stop()
        self.create_tables_patch.stop()
        self.engine.dispose()
        self.temp_directory.cleanup()

    def create_ticket(
        self,
        *,
        ai_suggested_reply: str = "",
        status: str = "open",
        final_response: str = "",
        channel: str = "web form",
    ) -> int:
        with Session(self.engine) as session:
            ticket = Ticket(
                customer_name="Test User",
                customer_email="test@example.com",
                subject="Resolve contract test",
                description="Verify server-side resolve invariants.",
                channel=channel,
                ai_suggested_reply=ai_suggested_reply,
                status=status,
                final_response=final_response,
            )
            session.add(ticket)
            session.commit()
            session.refresh(ticket)
            assert ticket.id is not None
            return ticket.id

    def get_ticket(self, ticket_id: int) -> Ticket:
        with Session(self.engine) as session:
            ticket = session.get(Ticket, ticket_id)
            assert ticket is not None
            session.expunge(ticket)
            return ticket

    def test_resolve_manual_response_without_ai_draft(self):
        ticket_id = self.create_ticket()

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": "Human-written response"},
        )

        self.assertEqual(response.status_code, 200)
        resolved = response.json()
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(
            resolved["final_response"],
            "Human-written response",
        )
        self.assertFalse(resolved["used_ai_suggestion"])
        self.assertFalse(resolved["was_human_edited"])

    def test_resolve_exact_ai_draft(self):
        ticket_id = self.create_ticket(
            ai_suggested_reply="  AI draft response  ",
        )

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": " AI draft response "},
        )

        self.assertEqual(response.status_code, 200)
        resolved = response.json()
        self.assertEqual(resolved["final_response"], "AI draft response")
        self.assertTrue(resolved["used_ai_suggestion"])
        self.assertFalse(resolved["was_human_edited"])

    def test_resolve_edited_ai_draft(self):
        ticket_id = self.create_ticket(
            ai_suggested_reply="AI draft response",
        )

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": "Agent-edited response", "response_origin": "ai_edited"},
        )

        self.assertEqual(response.status_code, 200)
        resolved = response.json()
        self.assertTrue(resolved["used_ai_suggestion"])
        self.assertTrue(resolved["was_human_edited"])

    def test_empty_final_response_is_rejected_and_ticket_stays_open(self):
        ticket_id = self.create_ticket()

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": ""},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.get_ticket(ticket_id).status, "open")

    def test_unrelated_manual_reply_with_existing_ai_is_not_attributed_to_ai(self):
        for origin in (None, "manual"):
            ticket_id = self.create_ticket(ai_suggested_reply="AI draft")
            payload = {"final_response": "Entirely human reply"}
            if origin:
                payload["response_origin"] = origin
            response = self.client.post(f"/tickets/{ticket_id}/resolve", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["used_ai_suggestion"])
            self.assertFalse(response.json()["was_human_edited"])

    def test_false_direct_ai_source_is_rejected(self):
        ticket_id = self.create_ticket(ai_suggested_reply="AI draft")
        response = self.client.post(f"/tickets/{ticket_id}/resolve", json={
            "final_response": "Different text", "response_origin": "ai_direct"})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.get_ticket(ticket_id).status, "open")

    def test_whitespace_final_response_is_rejected_and_ticket_stays_open(self):
        ticket_id = self.create_ticket()

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": "   "},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.get_ticket(ticket_id).status, "open")

    def test_nonexistent_ticket_returns_not_found(self):
        response = self.client.post(
            "/tickets/999999/resolve",
            json={"final_response": "Valid response"},
        )

        self.assertEqual(response.status_code, 404)

    def test_already_resolved_ticket_returns_conflict(self):
        ticket_id = self.create_ticket(
            status="resolved",
            final_response="Previously resolved",
        )

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": "Second response"},
        )

        self.assertEqual(response.status_code, 409)
        ticket = self.get_ticket(ticket_id)
        self.assertEqual(ticket.final_response, "Previously resolved")

    def test_email_ticket_requires_send_and_resolve_action(self):
        ticket_id = self.create_ticket(channel="email")

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={"final_response": "Approved Email response"},
        )

        self.assertEqual(response.status_code, 409)
        ticket = self.get_ticket(ticket_id)
        self.assertEqual(ticket.status, "open")
        self.assertEqual(ticket.final_response, "")

    def test_old_generic_patch_cannot_bypass_resolve_rules(self):
        ticket_id = self.create_ticket()

        response = self.client.patch(
            f"/tickets/{ticket_id}",
            json={"status": "resolved"},
        )

        self.assertIn(response.status_code, {404, 405})
        ticket = self.get_ticket(ticket_id)
        self.assertEqual(ticket.status, "open")
        self.assertEqual(ticket.final_response, "")

    def test_resolve_rejects_client_owned_workflow_fields(self):
        ticket_id = self.create_ticket()

        response = self.client.post(
            f"/tickets/{ticket_id}/resolve",
            json={
                "final_response": "Valid response",
                "status": "resolved",
                "used_ai_suggestion": True,
            },
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.get_ticket(ticket_id).status, "open")

    def test_openapi_exposes_only_the_resolve_business_action(self):
        openapi = self.client.get("/openapi.json").json()
        resolve_schema = openapi["components"]["schemas"][
            "TicketResolveRequest"
        ]

        self.assertEqual(
            set(resolve_schema["properties"]),
            {"final_response", "response_origin"},
        )
        self.assertFalse(resolve_schema["additionalProperties"])

        resolve_operation = openapi["paths"][
            "/tickets/{ticket_id}/resolve"
        ]["post"]
        self.assertTrue(
            {"200", "404", "409", "422"}.issubset(
                resolve_operation["responses"]
            )
        )
        self.assertFalse(
            any(
                "patch" in operations
                for operations in openapi["paths"].values()
            )
        )


if __name__ == "__main__":
    unittest.main()
