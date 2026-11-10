"""2026-10-09 authorized one-call acceptance of constrained problem-quote IDs.

Reuse persisted TK-0031 evidence; keep formal task limits and previous audits.
"""
import importlib
from pathlib import Path


if __name__ == "__main__":
    acceptance = importlib.import_module("verify-quality-endpoint-once")
    raise SystemExit(acceptance.main(
        audit_path=Path(__file__).resolve().parents[1] / "artifacts" / "controlled-quality-20261009-quote-selection-acceptance.json",
        authorization="owner_approved_one_azure_TK0031_quote_selection_fix_20261009",
    ))
