from pathlib import Path
import subprocess
from unittest.mock import patch

import main
from support import BackendTestCase


class SecurityAuditTests(BackendTestCase):
    def test_sql_payloads_are_literal_data_in_intake_and_filtered_knowledge_query(self):
        self.add_knowledge(knowledge_id="SECURITY-KB", category="Payment")
        for payload in ("' OR 1=1 --", "'; DROP TABLE ticket; --", "admin'--"):
            with self.subTest(payload=payload):
                response = self.client.post("/tickets", json={
                    "subject": payload, "description": payload, "channel": "web form"})
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["subject"], payload)
                filtered = self.client.get("/knowledge", params={"category": payload})
                self.assertEqual(filtered.status_code, 200)
                self.assertEqual(filtered.json(), [])
        self.assertEqual(self.count_tickets(), 3)
        self.assertEqual(len(self.client.get("/knowledge").json()), 1)
        self.assertEqual(len(self.client.get("/tickets").json()), 3)

    def test_blank_required_ticket_text_is_rejected_without_writes(self):
        for field in ("subject", "description"):
            for value in ("", " \t\n"):
                with self.subTest(field=field, value=value):
                    data = {"subject": "Valid", "description": "Valid", "channel": "web form"}
                    data[field] = value
                    self.assertEqual(self.client.post("/tickets", json=data).status_code, 422)
        self.assertEqual(self.count_tickets(), 0)

    def test_knowledge_link_rejects_unknown_fields(self):
        ticket = self.create_ticket(channel="web form")
        self.assertEqual(self.client.post(f"/tickets/{ticket.id}/knowledge", json={
            "knowledge_ids": [], "status": "resolved"}).status_code, 422)
        self.assertEqual(self.get_ticket(ticket.id).status, "open")

    def test_invalid_and_nonexistent_ids_do_not_reach_providers(self):
        routes = ("knowledge", "ai-analysis", "ai-reply", "knowledge/retrieve", "ai-workflow",
                  "resolve", "email/send-and-resolve")
        with patch.object(main, "analyze_ticket") as analysis, \
             patch.object(main, "generate_suggested_reply") as reply, \
             patch.object(main, "create_email_outbound_provider_from_environment") as smtp:
            for route in routes:
                data = {"knowledge_ids": []} if route == "knowledge" else {"final_response": "Approved"} if route in ("resolve", "email/send-and-resolve") else None
                for ticket_id, status in (("not-an-id", 422), ("999999", 404), ("-1", 404)):
                    with self.subTest(route=route, ticket_id=ticket_id):
                        self.assertEqual(self.client.post(f"/tickets/{ticket_id}/{route}", json=data).status_code, status)
            analysis.assert_not_called()
            reply.assert_not_called()
            smtp.assert_not_called()

    def test_invalid_inbound_limit_rejected_before_provider(self):
        with patch.object(main, "create_email_provider_from_environment") as provider:
            for value in ("0", "21", "-1", "invalid"):
                self.assertEqual(self.client.post("/email/inbound/sync", params={"limit": value}).status_code, 422)
            provider.assert_not_called()

    def test_cors_allows_explicit_local_origin_not_untrusted_origin(self):
        headers = {"Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "POST"}
        allowed = self.client.options("/tickets", headers=headers)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["access-control-allow-origin"], headers["Origin"])
        headers["Origin"] = "https://untrusted.example.com"
        denied = self.client.options("/tickets", headers=headers)
        self.assertEqual(denied.status_code, 400)
        self.assertNotIn("access-control-allow-origin", denied.headers)

    def test_env_credentials_not_tracked_and_examples_have_no_real_secrets(self):
        root = Path(__file__).resolve().parents[2]
        tracked = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
        self.assertFalse(any(Path(path).name == ".env" for path in tracked))
        for path in (".env", "backend/.env"):
            self.assertEqual(subprocess.run(["git", "check-ignore", path], cwd=root,
                                           capture_output=True).returncode, 0)
        from dotenv import dotenv_values
        values = dotenv_values(root / "backend/.env.example")
        for key in ("GEMINI_API_KEY", "EMAIL_IMAP_APP_PASSWORD", "EMAIL_SMTP_APP_PASSWORD"):
            self.assertFalse(values.get(key))
        from sqlalchemy.engine import make_url
        self.assertEqual(make_url(values["DATABASE_URL"]).password, "password")
