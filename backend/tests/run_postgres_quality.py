"""Local PostgreSQL + Fake evaluator tests, never a model-quality evaluation.

Run from repository root: backend/.venv/Scripts/python.exe -B backend/tests/run_postgres_quality.py
Password is terminal-only. Each test owns a random schema; no public data writes.
"""
import getpass
import os
from pathlib import Path
import socket
import sys
import unittest
from uuid import uuid4
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def main():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    password = getpass.getpass("rag_phase5 DB password (hidden, not saved): ")
    base = create_engine(URL.create("postgresql+psycopg", username="rag_phase5",
        password=password, host="127.0.0.1", port=5433,
        database="ticket_copilot_rag_phase5"), echo=False, hide_parameters=True)
    password = None
    try:
        with base.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        base.dispose()
        print("DB unavailable. Check container/port/password; no tests executed.")
        return 1

    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def local_only(original):
        def guarded(sock, address):
            if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1"}:
                raise AssertionError("External network forbidden in Fake evaluator acceptance")
            return original(sock, address)
        return guarded

    with patch.dict(os.environ, {"DATABASE_URL": "sqlite://", "RAG_MODE": "legacy",
            "GOOGLE_API_KEY": "offline-test-placeholder", "APP_ENV": "local",
            "QUALITY_EVALUATION_ENABLED": "false", "EMAIL_MODE": "demo", "DEMO_OPERATION_LOG": ""}), \
         patch("dotenv.load_dotenv", return_value=False), \
         patch.object(socket.socket, "connect", local_only(original_connect)), \
         patch.object(socket.socket, "connect_ex", local_only(original_connect_ex)):
        from test_quality_evaluation import QualityPersistenceTests

        class PostgresQualityTests(QualityPersistenceTests):
            def setUp(self):
                self.test_schema = "quality_acceptance_" + uuid4().hex
                self.schema_owned = False
                # Generated identifier only, never an input from the user.
                quoted = base.dialect.identifier_preparer.quote_schema(self.test_schema)
                with base.begin() as connection:
                    connection.execute(text(f"CREATE SCHEMA {quoted}"))
                self.schema_owned = True
                self.addCleanup(self.remove_owned_schema)
                isolated = base.execution_options(schema_translate_map={None: self.test_schema})
                # Reuse the exact persistence test fixtures/assertions, swapping
                # only their SQLite factory for this schema-translated PG engine.
                with patch("test_quality_evaluation.create_engine", return_value=isolated):
                    super().setUp()

            def remove_owned_schema(self):
                if not self.schema_owned:
                    return
                if not self.test_schema.startswith("quality_acceptance_") or len(self.test_schema) != 51:
                    raise RuntimeError("Unsafe test schema cleanup refused")
                quoted = base.dialect.identifier_preparer.quote_schema(self.test_schema)
                with base.begin() as connection:
                    connection.execute(text(f"DROP SCHEMA {quoted} CASCADE"))
                self.schema_owned = False

        # Do not print raw SQL/provider exceptions: unittest tracebacks may carry
        # input data. Report test names/statuses and keep failures explicitly red.
        class SafeResult(unittest.TestResult):
            def addSuccess(self, test):
                super().addSuccess(test)
                print("PASS " + test._testMethodName)

            def addFailure(self, test, error):
                super().addFailure(test, error)
                print("FAIL " + test._testMethodName + " [AssertionError; details withheld]")

            def addError(self, test, error):
                super().addError(test, error)
                print("ERROR " + test._testMethodName + " [details withheld]")

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(PostgresQualityTests)
        with patch("services.quality_evaluation_service.AzureOpenAI", side_effect=AssertionError("Live model forbidden")), \
             patch("google.genai.Client", side_effect=AssertionError("Live model forbidden")):
            result = SafeResult()
            suite.run(result)
        base.dispose()
        print(f"PostgreSQL/Fake: {result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors")
        print("External AI calls: 0. No public application records were intentionally written.")
        if not result.wasSuccessful():
            print("If cleanup failed, retain the quality_acceptance_* schema for inspection; do not delete public tables.")
        return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
