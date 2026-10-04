"""Target guards are unit tested; only explicit tooling connects to PostgreSQL."""
import unittest
from unittest.mock import patch

from verify_document_rag_postgres import checked_url, main


class Phase5PostgresVerifierTests(unittest.TestCase):
    def test_accepts_only_isolated_target(self):
        url = checked_url("postgresql+psycopg://fake:fake@127.0.0.1:5433/ticket_copilot_rag_phase5")
        self.assertEqual(url.database, "ticket_copilot_rag_phase5")
        for target in (
            "sqlite://", "", "postgresql+psycopg://localhost:5432/ticket_copilot_dev",
            "postgresql+psycopg://remote:5433/ticket_copilot_rag_phase5",
            "postgresql+psycopg://localhost:5433/ticket_copilot_rag_phase5?host=remote",
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                checked_url(target)

    def test_failure_does_not_print_credentials_or_exception_payload(self):
        with patch("verify_document_rag_postgres.verify",
                   side_effect=RuntimeError("fake-secret-sensitive-payload")), patch("builtins.print") as output:
            self.assertEqual(main(), 1)
        self.assertNotIn("fake-secret", str(output.call_args))
        self.assertIn("RuntimeError", str(output.call_args))
