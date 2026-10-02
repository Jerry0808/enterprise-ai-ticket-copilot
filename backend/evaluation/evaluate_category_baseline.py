from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Sequence


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from models import KnowledgeEntry  # noqa: E402
from seed_knowledge import knowledge_items  # noqa: E402


DATASET_PATH = Path(__file__).with_name("retrieval_cases.json")
VALID_DIFFICULTIES = {"easy", "medium", "hard"}


def load_cases(dataset_path: Path = DATASET_PATH) -> list[dict[str, Any]]:
    """Load the fixed, human-labeled retrieval evaluation cases."""
    with dataset_path.open(encoding="utf-8") as dataset_file:
        cases = json.load(dataset_file)

    if not isinstance(cases, list):
        raise ValueError("Evaluation dataset must be a JSON array.")

    return cases


def build_knowledge_index(
    articles: Sequence[KnowledgeEntry] = knowledge_items,
) -> dict[str, KnowledgeEntry]:
    index = {article.id: article for article in articles}
    if len(index) != len(articles):
        raise ValueError("Knowledge seed dataset contains duplicate KB IDs.")
    return index


def validate_cases(
    cases: list[dict[str, Any]],
    articles: Sequence[KnowledgeEntry] = knowledge_items,
) -> None:
    """Fail loudly when Gold Dataset references or labels are inconsistent."""
    if len(cases) != 20:
        raise ValueError(f"Expected exactly 20 evaluation cases; found {len(cases)}.")

    knowledge_index = build_knowledge_index(articles)
    valid_categories = {article.category for article in articles}
    seen_case_ids: set[str] = set()

    required_fields = {
        "case_id",
        "subject",
        "description",
        "expected_category",
        "primary_relevant_kb_ids",
        "secondary_relevant_kb_ids",
        "difficulty",
        "rationale",
    }

    for position, case in enumerate(cases, start=1):
        missing_fields = required_fields.difference(case)
        if missing_fields:
            raise ValueError(
                f"Case at position {position} is missing fields: "
                f"{', '.join(sorted(missing_fields))}."
            )

        case_id = case["case_id"]
        if case_id in seen_case_ids:
            raise ValueError(f"Duplicate case_id: {case_id}.")
        seen_case_ids.add(case_id)

        if case["expected_category"] not in valid_categories:
            raise ValueError(
                f"{case_id} has unsupported category: {case['expected_category']}."
            )

        primary_ids = case["primary_relevant_kb_ids"]
        secondary_ids = case["secondary_relevant_kb_ids"]
        if not isinstance(primary_ids, list) or len(primary_ids) != 1:
            raise ValueError(f"{case_id} must have exactly one Primary KB ID.")
        if not isinstance(secondary_ids, list):
            raise ValueError(f"{case_id} Secondary KB IDs must be a list.")
        if len(set(secondary_ids)) != len(secondary_ids):
            raise ValueError(f"{case_id} contains duplicate Secondary KB IDs.")
        if primary_ids[0] in secondary_ids:
            raise ValueError(f"{case_id} repeats its Primary KB in Secondary KBs.")

        for knowledge_id in [*primary_ids, *secondary_ids]:
            if knowledge_id not in knowledge_index:
                raise ValueError(f"{case_id} references unknown KB ID: {knowledge_id}.")

        if case["difficulty"] not in VALID_DIFFICULTIES:
            raise ValueError(
                f"{case_id} has unsupported difficulty: {case['difficulty']}."
            )

        for text_field in ("case_id", "subject", "description", "rationale"):
            value = case[text_field]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{case_id} has an empty {text_field} value.")


def select_category_candidates(
    category: str,
    articles: Sequence[KnowledgeEntry] = knowledge_items,
) -> list[KnowledgeEntry]:
    """Reproduce the current exact-category, unranked candidate selection."""
    return [article for article in articles if article.category == category]


def evaluate_category_baseline(
    cases: list[dict[str, Any]],
    articles: Sequence[KnowledgeEntry] = knowledge_items,
) -> dict[str, Any]:
    validate_cases(cases, articles)
    knowledge_index = build_knowledge_index(articles)

    primary_found_count = 0
    secondary_found = 0
    secondary_total = 0
    total_candidates = 0
    total_relevant_candidates = 0
    candidate_counts: list[int] = []
    per_case_ratios: list[float] = []
    cross_category_secondary_misses: list[dict[str, str]] = []
    per_case_results: list[dict[str, Any]] = []

    for case in cases:
        candidates = select_category_candidates(case["expected_category"], articles)
        candidate_ids = {article.id for article in candidates}
        primary_id = case["primary_relevant_kb_ids"][0]
        secondary_ids = case["secondary_relevant_kb_ids"]

        primary_found = primary_id in candidate_ids
        found_secondary_ids = [
            knowledge_id for knowledge_id in secondary_ids if knowledge_id in candidate_ids
        ]
        missed_secondary_ids = [
            knowledge_id for knowledge_id in secondary_ids if knowledge_id not in candidate_ids
        ]
        relevant_ids = {primary_id, *secondary_ids}
        relevant_candidate_count = len(candidate_ids.intersection(relevant_ids))
        candidate_count = len(candidate_ids)
        relevant_candidate_ratio = (
            relevant_candidate_count / candidate_count if candidate_count else 0.0
        )

        primary_found_count += int(primary_found)
        secondary_found += len(found_secondary_ids)
        secondary_total += len(secondary_ids)
        total_candidates += candidate_count
        total_relevant_candidates += relevant_candidate_count
        candidate_counts.append(candidate_count)
        per_case_ratios.append(relevant_candidate_ratio)

        for knowledge_id in missed_secondary_ids:
            article_category = knowledge_index[knowledge_id].category
            if article_category != case["expected_category"]:
                cross_category_secondary_misses.append(
                    {
                        "case_id": case["case_id"],
                        "kb_id": knowledge_id,
                        "kb_category": article_category,
                        "expected_category": case["expected_category"],
                    }
                )

        per_case_results.append(
            {
                "case_id": case["case_id"],
                "expected_category": case["expected_category"],
                "candidate_count": candidate_count,
                "primary_found": primary_found,
                "secondary_found": len(found_secondary_ids),
                "secondary_total": len(secondary_ids),
                "relevant_candidate_count": relevant_candidate_count,
                "relevant_candidate_ratio": relevant_candidate_ratio,
                "missed_secondary_ids": missed_secondary_ids,
            }
        )

    case_count = len(cases)
    return {
        "case_count": case_count,
        "difficulty_distribution": dict(Counter(case["difficulty"] for case in cases)),
        "cases_with_secondary_labels": sum(
            bool(case["secondary_relevant_kb_ids"]) for case in cases
        ),
        "primary_found_count": primary_found_count,
        "primary_coverage_rate": primary_found_count / case_count,
        "secondary_found": secondary_found,
        "secondary_total": secondary_total,
        "secondary_coverage_rate": (
            secondary_found / secondary_total if secondary_total else 0.0
        ),
        "average_candidate_set_size": total_candidates / case_count,
        "min_candidate_set_size": min(candidate_counts),
        "max_candidate_set_size": max(candidate_counts),
        "average_relevant_candidate_ratio": sum(per_case_ratios) / case_count,
        "aggregate_relevant_candidate_ratio": (
            total_relevant_candidates / total_candidates if total_candidates else 0.0
        ),
        "total_relevant_candidates": total_relevant_candidates,
        "total_candidates": total_candidates,
        "cross_category_secondary_misses": cross_category_secondary_misses,
        "per_case_results": per_case_results,
    }


def format_report(metrics: dict[str, Any]) -> str:
    lines = [
        "CATEGORY RETRIEVAL BASELINE",
        "",
        f"Cases: {metrics['case_count']}",
        (
            "Difficulty: "
            f"easy={metrics['difficulty_distribution'].get('easy', 0)}, "
            f"medium={metrics['difficulty_distribution'].get('medium', 0)}, "
            f"hard={metrics['difficulty_distribution'].get('hard', 0)}"
        ),
        f"Cases with Secondary labels: {metrics['cases_with_secondary_labels']}",
        "",
        "Primary Coverage:",
        f"  {metrics['primary_found_count']} / {metrics['case_count']}",
        f"  Rate: {metrics['primary_coverage_rate']:.2%}",
        "",
        "Secondary Coverage:",
        f"  {metrics['secondary_found']} / {metrics['secondary_total']}",
        f"  Rate: {metrics['secondary_coverage_rate']:.2%}",
        "",
        "Candidate Set Size:",
        f"  Average: {metrics['average_candidate_set_size']:.2f}",
        f"  Min: {metrics['min_candidate_set_size']}",
        f"  Max: {metrics['max_candidate_set_size']}",
        "",
        "Relevant Candidate Ratio:",
        f"  Average per case: {metrics['average_relevant_candidate_ratio']:.2%}",
        (
            "  Aggregate: "
            f"{metrics['total_relevant_candidates']} / {metrics['total_candidates']} "
            f"({metrics['aggregate_relevant_candidate_ratio']:.2%})"
        ),
        "",
        "Cross-category Secondary Misses:",
    ]

    misses = metrics["cross_category_secondary_misses"]
    if misses:
        for miss in misses:
            lines.append(
                "  "
                f"{miss['case_id']}: {miss['kb_id']} "
                f"({miss['kb_category']} outside {miss['expected_category']})"
            )
    else:
        lines.append("  None")

    lines.extend(["", "Per-case Results:"])
    for result in metrics["per_case_results"]:
        secondary = f"{result['secondary_found']}/{result['secondary_total']}"
        missed = ",".join(result["missed_secondary_ids"]) or "none"
        lines.append(
            f"  {result['case_id']} | {result['expected_category']} | "
            f"candidates={result['candidate_count']} | "
            f"primary={'yes' if result['primary_found'] else 'no'} | "
            f"secondary={secondary} | "
            f"relevant_ratio={result['relevant_candidate_ratio']:.2%} | "
            f"missed_secondary={missed}"
        )

    lines.extend(
        [
            "",
            "Interpretation:",
            "  Primary coverage is expected to be high because the human Gold Category",
            "  returns every article in that coarse category. This does not demonstrate",
            "  ranking quality. The baseline exposes unranked candidate noise and cannot",
            "  recover useful Secondary articles stored under another category.",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    cases = load_cases()
    metrics = evaluate_category_baseline(cases)
    print(format_report(metrics))


if __name__ == "__main__":
    main()
