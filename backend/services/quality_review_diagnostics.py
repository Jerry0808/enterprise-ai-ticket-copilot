"""Hash-only evidence diagnostics and offline reference replay; never semantic proof."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256

from services.quality_contracts import EvidenceError
from services.quality_context_service import validate_bundle
from services.quality_review_contracts import SelectedReview

VALIDATOR_VERSION = "criterion_evidence_validation_2"
FIELDS = {
    "draft_span_ids": "draft",
    "policy_span_ids": "policy",
    "fact_span_ids": "verified_fact",
}


def id_hash(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


class ReferenceEvidenceError(EvidenceError):
    def __init__(self, diagnostic):
        super().__init__("invalid_criterion_evidence")
        self.diagnostic = deepcopy(diagnostic)


def reference_catalog(bundle, draft_ids):
    # IDs are hashed even when valid: unknown model text never reaches diagnostics.
    roles = {}
    for span in bundle.spans:
        if span.role != "draft":
            roles.setdefault(id_hash(span.span_id), set()).add(span.role)
    for key in draft_ids:
        roles.setdefault(id_hash(key), set()).add("draft")
    return {
        "roles": roles,
        "source_ids": {id_hash(s.source_id) for s in bundle.sources},
        "clause_ids": {id_hash(p.paragraph_id) for s in bundle.sources for p in s.paragraphs},
    }


def check_reference_hashes(criterion_id, index, field, hashes, catalog):
    """Return first failure with deterministic counts; never expose arbitrary IDs."""
    role = FIELDS[field]
    counts = Counter(hashes)
    duplicate_count = sum(n - 1 for n in counts.values())
    invalid_count = sum(role not in catalog["roles"].get(key, set()) for key in hashes)
    for position, key in enumerate(hashes):
        if counts[key] > 1:
            reason = "duplicate_id"
        elif role in catalog["roles"].get(key, set()):
            continue
        elif key == id_hash(""):
            reason = "empty_id"
        elif key in catalog["roles"]:
            reason = "wrong_source_type"
        elif key in catalog["source_ids"]:
            reason = "source_id_instead_of_span_id"
        elif key in catalog["clause_ids"]:
            reason = "policy_clause_id_instead_of_span_id"
        else:
            reason = "unknown_id"
        return dict(validator_version=VALIDATOR_VERSION, criterion_id=criterion_id,
            field_path=f"results[{index}].{field}[{position}]", evidence_type=role,
            failure_reason=reason, reference_count=len(hashes), duplicate_count=duplicate_count,
            invalid_count=invalid_count, reference_index=position, reference_sha256=key)
    return None


def reference_projection(raw, bundle):
    """Bounded, typed ID hashes only; no Prompt, free text, raw IDs or verdicts."""
    selected = SelectedReview.model_validate_json(raw)
    return dict(version=VALIDATOR_VERSION, context_hash=bundle.input_hash,
        replay_scope="reference_membership_and_duplicates_only_not_semantics",
        results=[dict(criterion_id=r.criterion_id,
                      **{field: [id_hash(key) for key in getattr(r, field)] for field in FIELDS})
                 for r in selected.results])


def replay_references(projection, bundle):
    """Replay only membership/type/duplicate checks against this exact context."""
    validate_bundle(bundle)
    if (not isinstance(projection, dict) or projection.get("version") != VALIDATOR_VERSION
            or projection.get("context_hash") != bundle.input_hash
            or projection.get("replay_scope") != "reference_membership_and_duplicates_only_not_semantics"):
        raise EvidenceError("reference_replay_context_mismatch")
    rows = projection.get("results")
    if not isinstance(rows, list) or len(rows) != 6:
        raise EvidenceError("invalid_reference_replay")
    ids = [r.get("criterion_id") if isinstance(r, dict) else None for r in rows]
    if any(not isinstance(key, str) for key in ids) or set(ids) != {f"Q{i}" for i in range(1, 7)}:
        raise EvidenceError("invalid_reference_replay")
    for row in rows:
        if set(row) != {"criterion_id", *FIELDS}:
            raise EvidenceError("invalid_reference_replay")
        for field in FIELDS:
            values = row[field]
            if not isinstance(values, list) or len(values) > 12 or any(
                    not isinstance(key, str) or len(key) != 64
                    or any(c not in "0123456789abcdef" for c in key) for key in values):
                raise EvidenceError("invalid_reference_replay")
    from services.quality_review_service import draft_spans
    catalog = reference_catalog(bundle, [s.span_id for s in draft_spans(bundle)])
    for index, row in enumerate(rows):
        for field in FIELDS:
            failure = check_reference_hashes(row["criterion_id"], index, field, row[field], catalog)
            if failure:
                return failure
    return None
