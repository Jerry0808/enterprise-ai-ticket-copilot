"""Offline regression runner: blocks non-loopback sockets and ignores local secrets.

Run from backend: .venv/Scripts/python.exe -B tests/run_offline.py
No live model, PostgreSQL or cloud acceptance is performed here.
"""
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
temp_root = ROOT.parent / "work" / "offline-tests"
temp_root.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(temp_root)
connect, connect_ex = socket.socket.connect, socket.socket.connect_ex


def only_loopback(original):
    def guarded(sock, address):
        if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("External network forbidden in offline tests")
        return original(sock, address)
    return guarded


if __name__ == "__main__":
    with patch.dict(os.environ, {"GOOGLE_API_KEY":"offline-test-placeholder", "RAG_MODE":"legacy",
            "QUALITY_EVALUATION_ENABLED":"false", "APP_ENV":"local", "EMAIL_MODE":"live",
            "DATABASE_URL":"sqlite://", "DEMO_OPERATION_LOG":"", "LOCAL_DEMO_NO_AUTH":"false", "AUTO_DRAFT_ON_CREATE":"false"}), \
         patch("dotenv.load_dotenv", return_value=False), \
         patch.object(socket.socket,"connect",only_loopback(connect)), \
         patch.object(socket.socket,"connect_ex",only_loopback(connect_ex)):
        pattern = sys.argv[1] if len(sys.argv) > 1 else "test_*.py"
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"),pattern=pattern)
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        sys.exit(not result.wasSuccessful())
