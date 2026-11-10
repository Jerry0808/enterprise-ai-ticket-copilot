"""2026-10-09 owner-authorized one-call acceptance of safe validation diagnostics.

Separate audit, same persisted TK-0031 evidence, no formal task changes.
"""
import importlib
from pathlib import Path


if __name__ == "__main__":
    acceptance = importlib.import_module("verify-quality-endpoint-once")
    raise SystemExit(acceptance.main(
        audit_path=Path(__file__).resolve().parents[1] / "artifacts" / "controlled-quality-20261009-diagnostics-acceptance.json",
        authorization="owner_approved_one_azure_TK0031_after_validation_diagnostics_20261009",
    ))
