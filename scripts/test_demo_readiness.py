"""Offline tests for demo tooling, not product tests."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("readiness", Path(__file__).with_name("demo-readiness.py"))
readiness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readiness)
FAKE_URL = "postgresql+psycopg://rag_phase5:synthetic-secret@127.0.0.1:5433/ticket_copilot_rag_phase5"


class ReadinessTests(unittest.TestCase):
    def test_wrong_target_never_connects(self):
        with patch.dict(os.environ, DATABASE_URL=FAKE_URL.replace("5433", "5432")), patch.object(readiness.psycopg, "connect") as connect:
            with self.assertRaises(ValueError):
                readiness.main()
            connect.assert_not_called()

    def run_fake(self, documents=7, corpus_only=False, row='synthetic-private-row', table='ticket', required=None):
        conn = MagicMock()
        results = [MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), [(row,)]]
        results[1].fetchone.return_value = (1,)
        results[2].fetchone.return_value = (documents, 7)
        results[3].fetchone.return_value = (12, 12)
        results[4].fetchall.return_value = [(table,)]
        conn.execute.side_effect = results
        connection = MagicMock()
        connection.__enter__.return_value = conn
        out = io.StringIO()
        with patch.dict(os.environ, DATABASE_URL=FAKE_URL), patch.object(readiness.psycopg, "connect", return_value=connection) as connect, patch.object(readiness, 'REQUIRED_TABLES', {table} if required is None else required), contextlib.redirect_stdout(out):
            readiness.main(corpus_only=corpus_only)
        self.assertIn("default_transaction_read_only=on", connect.call_args.kwargs["options"])
        self.assertNotIn("synthetic-secret", out.getvalue())
        self.assertNotIn("synthetic-private-row", out.getvalue())
        return out.getvalue()

    def test_valid_counts_deterministic_safe_metadata(self):
        self.assertEqual(self.run_fake(), self.run_fake())

    def test_count_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            self.run_fake(documents=6)

    def test_interactive_allows_ticket_writes_but_corpus_change_is_detected(self):
        self.assertEqual(self.run_fake(corpus_only=True, row='old'), self.run_fake(corpus_only=True, row='new'))
        self.assertNotEqual(self.run_fake(corpus_only=True, table='knowledge_chunk', row='old'), self.run_fake(corpus_only=True, table='knowledge_chunk', row='new'))

    def test_replay_detects_application_write(self):
        self.assertNotEqual(self.run_fake(row='old'), self.run_fake(row='new'))

    def test_missing_schema_refuses_before_backend(self):
        with self.assertRaises(ValueError):
            self.run_fake(required={'missing_table'})


if __name__ == "__main__":
    unittest.main()
