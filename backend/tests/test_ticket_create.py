from datetime import datetime, timedelta, timezone

from sqlmodel import Session

from models import Ticket, TicketPublic
from support import BackendTestCase


class TicketCreateTests(BackendTestCase):
    def valid_payload(self) -> dict[str, str]:
        return {
            "customer_name": "API Test User",
            "customer_email": "api-test@example.com",
            "subject": "API contract test",
            "description": "Testing ticket creation and persistence.",
            "channel": "web form",
        }

    def test_valid_creation_uses_backend_owned_defaults(self):
        response = self.client.post("/tickets", json=self.valid_payload())

        self.assertEqual(response.status_code, 201)
        ticket = response.json()
        self.assertIsInstance(ticket["id"], int)
        self.assertTrue(ticket["created_at"])
        self.assertTrue(ticket["created_at"].endswith("Z"))
        self.assertEqual(ticket["category"], "Other")
        self.assertEqual(ticket["priority"], "medium")
        self.assertEqual(ticket["status"], "open")
        self.assertEqual(ticket["ai_summary"], "")
        self.assertEqual(ticket["ai_suggested_reply"], "")
        self.assertEqual(ticket["final_response"], "")
        self.assertFalse(ticket["used_ai_suggestion"])
        self.assertFalse(ticket["was_human_edited"])

    def test_channel_is_normalized_to_canonical_value(self):
        payload = self.valid_payload()
        payload["channel"] = " Web_Form "

        response = self.client.post("/tickets", json=payload)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["channel"], "web form")
        ticket = self.get_ticket(response.json()["id"])
        self.assertEqual(ticket.channel, "web form")

    def test_invalid_channel_is_rejected_without_persistence(self):
        payload = self.valid_payload()
        payload["channel"] = "banana"

        response = self.client.post("/tickets", json=payload)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.count_tickets(), 0)

    def test_server_owned_fields_are_forbidden_without_persistence(self):
        payload = {
            **self.valid_payload(),
            "status": "resolved",
            "ai_summary": "client-supplied analysis",
            "final_response": "client-supplied response",
        }

        response = self.client.post("/tickets", json=payload)

        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.count_tickets(), 0)

    def test_required_intake_fields_are_rejected_when_missing(self):
        for missing_field in ("subject", "description", "channel"):
            with self.subTest(missing_field=missing_field):
                payload = self.valid_payload()
                payload.pop(missing_field)

                response = self.client.post("/tickets", json=payload)

                self.assertEqual(response.status_code, 422)
                self.assertEqual(self.count_tickets(), 0)

    def test_customer_identity_fields_use_current_optional_defaults(self):
        payload = self.valid_payload()
        payload.pop("customer_name")
        payload.pop("customer_email")

        response = self.client.post("/tickets", json=payload)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["customer_name"], "")
        self.assertEqual(response.json()["customer_email"], "")

    def test_empty_database_returns_empty_ticket_collection(self):
        response = self.client.get("/tickets")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_created_ticket_is_readable_through_get_tickets(self):
        created_response = self.client.post(
            "/tickets",
            json=self.valid_payload(),
        )
        created = created_response.json()

        response = self.client.get("/tickets")

        self.assertEqual(response.status_code, 200)
        tickets = response.json()
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["id"], created["id"])
        self.assertEqual(tickets[0]["subject"], created["subject"])
        self.assertTrue(tickets[0]["created_at"])
        self.assertEqual(tickets[0]["created_at"], created["created_at"])

    def test_existing_naive_utc_timestamp_is_explicit_in_api_without_db_rewrite(self):
        stored_utc = datetime(2026, 10, 4, 14, 49, 17, 189023)
        with Session(self.engine) as session:
            ticket = Ticket(**self.valid_payload(), created_at=stored_utc)
            session.add(ticket)
            session.commit()
            ticket_id = ticket.id

        response = self.client.get("/tickets")
        self.assertEqual(response.status_code, 200)
        value = response.json()[0]["created_at"]
        self.assertEqual(value, "2026-10-04T14:49:17.189023Z")
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        self.assertEqual(instant.astimezone(timezone(timedelta(hours=8))).hour, 22)
        self.assertEqual(self.get_ticket(ticket_id).created_at, stored_utc)

    def test_response_normalizes_aware_timestamp_without_changing_instant(self):
        local = datetime(2026, 10, 4, 22, 49, 17, tzinfo=timezone(timedelta(hours=8)))
        ticket = TicketPublic(**self.valid_payload(), id=1, created_at=local)
        self.assertEqual(ticket.model_dump(mode="json")["created_at"], "2026-10-04T14:49:17Z")
        self.assertEqual(ticket.created_at.timestamp(), local.timestamp())
