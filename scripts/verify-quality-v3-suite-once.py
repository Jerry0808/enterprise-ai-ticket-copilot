"""Same immutable cases/gold as v2, separate v3 authorization and audit.

Default is offline preflight. --execute is only for the owner's approved batch.
Never delete an existing audit to rerun this authorization.
"""
import importlib
from pathlib import Path


if __name__ == "__main__":
    runner = importlib.import_module("verify-quality-v2-suite-once")
    raise SystemExit(runner.main(
        rule_version="quality_four_dimensions_v3",
        audit_path=Path(__file__).resolve().parents[1] / "artifacts/controlled-quality-v3-suite-20261009.json",
        authorization="owner_approved_low_volume_v3_same_three_cases_20261009"))
