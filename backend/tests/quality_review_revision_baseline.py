"""Explicit revision overlay: preserve historical manifests, pin authorized current files."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REVISION = ROOT / "docs/quality-review/reference-diagnostics-1/REVISION_MANIFEST.json"
BEFORE = ROOT / "docs/quality-review/reference-diagnostics-1/BEFORE_HASHES.json"
AUTHORIZED = {"backend/services/quality_review_service.py", "backend/services/quality_review_adapter.py"}


def revised_hash(path, historical):
    if path not in AUTHORIZED:
        return historical
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    revision = json.loads(REVISION.read_text(encoding="utf-8"))
    assert set(revision["authorized_changed_paths"]) == AUTHORIZED
    assert before[path] == historical
    return revision["current_hashes"][path]


def revised_diagnostic(case_id, historical):
    revision = json.loads(REVISION.read_text(encoding="utf-8"))
    current = next(row["diagnostic"] for row in revision["inputs"] if row["case_id"] == case_id)
    for key in ("input_hash", "prompt_hash", "prompt_version", "rubric_hash", "rubric_version", "parameters"):
        assert historical[key] == current[key], key
    return current
