from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from dotenv import load_dotenv
from google import genai
from google.genai import types


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.evaluate_category_baseline import (  # noqa: E402
    evaluate_category_baseline,
    load_cases,
    validate_cases,
)
from models import KnowledgeEntry  # noqa: E402
from seed_knowledge import knowledge_items  # noqa: E402


EMBEDDING_PROVIDER = "Google Gemini Developer API"
EMBEDDING_MODEL = "gemini-embedding-001"
QUERY_TASK_TYPE = "RETRIEVAL_QUERY"
DOCUMENT_TASK_TYPE = "RETRIEVAL_DOCUMENT"
TOP_K = 3


@dataclass(frozen=True)
class RankedKnowledge:
    kb_id: str
    title: str
    similarity: float


def build_ticket_text(case: dict[str, Any]) -> str:
    return f"Subject: {case['subject']}\nDescription: {case['description']}"


def build_knowledge_text(article: KnowledgeEntry) -> str:
    return f"Title: {article.title}\nContent: {article.content}"


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right:
        raise ValueError("Cosine similarity requires non-empty vectors.")
    if len(left) != len(right):
        raise ValueError("Cosine similarity requires vectors of equal length.")

    dot_product = math.fsum(a * b for a, b in zip(left, right))
    left_magnitude = math.sqrt(math.fsum(value * value for value in left))
    right_magnitude = math.sqrt(math.fsum(value * value for value in right))
    if left_magnitude == 0 or right_magnitude == 0:
        raise ValueError("Cosine similarity is undefined for a zero vector.")

    return dot_product / (left_magnitude * right_magnitude)


def rank_knowledge(
    query_vector: Sequence[float],
    articles: Sequence[KnowledgeEntry],
    document_vectors: Sequence[Sequence[float]],
    top_k: int = TOP_K,
) -> list[RankedKnowledge]:
    if top_k < 1:
        raise ValueError("top_k must be at least 1.")
    if len(articles) != len(document_vectors):
        raise ValueError("Each Knowledge Article must have exactly one vector.")

    ranked = [
        RankedKnowledge(
            kb_id=article.id,
            title=article.title,
            similarity=cosine_similarity(query_vector, vector),
        )
        for article, vector in zip(articles, document_vectors)
    ]
    ranked.sort(key=lambda result: (-result.similarity, result.kb_id))
    return ranked[:top_k]


def _extract_vectors(
    response: types.EmbedContentResponse,
    expected_count: int,
    label: str,
) -> list[list[float]]:
    embeddings = response.embeddings
    if embeddings is None or len(embeddings) != expected_count:
        actual_count = 0 if embeddings is None else len(embeddings)
        raise RuntimeError(
            f"Incomplete {label} embedding response: expected {expected_count}, "
            f"received {actual_count}."
        )

    vectors: list[list[float]] = []
    for index, embedding in enumerate(embeddings):
        if not embedding.values:
            raise RuntimeError(f"{label} embedding {index} has no vector values.")
        vectors.append(embedding.values)

    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) != 1:
        raise RuntimeError(f"{label} embeddings have inconsistent dimensions.")
    return vectors


def embed_corpus(
    client: genai.Client,
    articles: Sequence[KnowledgeEntry],
) -> list[list[float]]:
    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=[build_knowledge_text(article) for article in articles],
        config=types.EmbedContentConfig(task_type=DOCUMENT_TASK_TYPE),
    )
    return _extract_vectors(response, len(articles), "Knowledge document")


def embed_queries(
    client: genai.Client,
    cases: Sequence[dict[str, Any]],
) -> list[list[float]]:
    response = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=[build_ticket_text(case) for case in cases],
        config=types.EmbedContentConfig(task_type=QUERY_TASK_TYPE),
    )
    return _extract_vectors(response, len(cases), "Ticket query")


def evaluate_rankings(
    cases: Sequence[dict[str, Any]],
    rankings: dict[str, Sequence[RankedKnowledge]],
) -> dict[str, Any]:
    if not cases:
        raise ValueError("At least one evaluation case is required.")

    primary_hit_at_1 = 0
    primary_hit_at_3 = 0
    reciprocal_rank_total = 0.0
    secondary_found = 0
    secondary_total = 0
    precision_at_3_total = 0.0
    relevant_hits = 0
    total_top_k_slots = 0
    per_case_results: list[dict[str, Any]] = []

    for case in cases:
        case_id = case["case_id"]
        if case_id not in rankings:
            raise ValueError(f"Missing semantic ranking for {case_id}.")

        top_results = list(rankings[case_id])[:TOP_K]
        ranked_ids = [result.kb_id for result in top_results]
        primary_id = case["primary_relevant_kb_ids"][0]
        secondary_ids = case["secondary_relevant_kb_ids"]
        relevant_ids = {primary_id, *secondary_ids}

        primary_rank = (
            ranked_ids.index(primary_id) + 1 if primary_id in ranked_ids else None
        )
        found_secondary_ids = [
            knowledge_id for knowledge_id in secondary_ids if knowledge_id in ranked_ids
        ]
        case_relevant_hits = len(relevant_ids.intersection(ranked_ids))

        primary_hit_at_1 += int(primary_rank == 1)
        primary_hit_at_3 += int(primary_rank is not None)
        reciprocal_rank_total += 0.0 if primary_rank is None else 1.0 / primary_rank
        secondary_found += len(found_secondary_ids)
        secondary_total += len(secondary_ids)
        relevant_hits += case_relevant_hits
        total_top_k_slots += len(top_results)
        precision_at_3_total += case_relevant_hits / TOP_K

        per_case_results.append(
            {
                "case_id": case_id,
                "difficulty": case["difficulty"],
                "expected_category": case["expected_category"],
                "primary_kb_id": primary_id,
                "secondary_kb_ids": secondary_ids,
                "top_results": [asdict(result) for result in top_results],
                "primary_rank": primary_rank,
                "secondary_found_ids": found_secondary_ids,
            }
        )

    case_count = len(cases)
    return {
        "case_count": case_count,
        "primary_hit_at_1_count": primary_hit_at_1,
        "primary_hit_at_1_rate": primary_hit_at_1 / case_count,
        "primary_hit_at_3_count": primary_hit_at_3,
        "primary_hit_at_3_rate": primary_hit_at_3 / case_count,
        "mrr_at_3": reciprocal_rank_total / case_count,
        "secondary_found": secondary_found,
        "secondary_total": secondary_total,
        "secondary_recall_at_3": (
            secondary_found / secondary_total if secondary_total else 0.0
        ),
        "macro_precision_at_3": precision_at_3_total / case_count,
        "aggregate_relevant_hits": relevant_hits,
        "aggregate_top_3_slots": total_top_k_slots,
        "aggregate_precision_at_3": (
            relevant_hits / total_top_k_slots if total_top_k_slots else 0.0
        ),
        "per_case_results": per_case_results,
    }


def build_metadata(
    vector_dimension: int,
    total_kb_documents: int,
    evaluation_cases: int,
) -> dict[str, Any]:
    return {
        "embedding_provider": EMBEDDING_PROVIDER,
        "embedding_model": EMBEDDING_MODEL,
        "google_genai_sdk_version": importlib.metadata.version("google-genai"),
        "output_vector_dimension": vector_dimension,
        "query_text_construction": "Subject: {subject}\\nDescription: {description}",
        "document_text_construction": "Title: {title}\\nContent: {content}",
        "query_task_type": QUERY_TASK_TYPE,
        "document_task_type": DOCUMENT_TASK_TYPE,
        "similarity_method": "cosine similarity (Python standard library)",
        "top_k": TOP_K,
        "total_kb_documents": total_kb_documents,
        "evaluation_cases": evaluation_cases,
        "embedding_api_calls": 2,
        "embedding_request_mode": "Standard synchronous API; list inputs, not Batch API",
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def format_report(
    metadata: dict[str, Any],
    metrics: dict[str, Any],
    category_baseline: dict[str, Any],
) -> str:
    lines = [
        "SEMANTIC RETRIEVAL EXPERIMENT V1",
        "",
        "Experiment Metadata:",
    ]
    for key, value in metadata.items():
        lines.append(f"  {key}: {value}")

    lines.extend(
        [
            "",
            "Semantic Metrics:",
            (
                "  Primary Hit@1: "
                f"{metrics['primary_hit_at_1_count']} / {metrics['case_count']} "
                f"({metrics['primary_hit_at_1_rate']:.2%})"
            ),
            (
                "  Primary Hit@3: "
                f"{metrics['primary_hit_at_3_count']} / {metrics['case_count']} "
                f"({metrics['primary_hit_at_3_rate']:.2%})"
            ),
            f"  MRR@3 (not found = 0): {metrics['mrr_at_3']:.4f}",
            (
                "  Secondary Recall@3: "
                f"{metrics['secondary_found']} / {metrics['secondary_total']} "
                f"({metrics['secondary_recall_at_3']:.2%})"
            ),
            f"  Macro Precision@3: {metrics['macro_precision_at_3']:.2%}",
            (
                "  Aggregate Precision@3: "
                f"{metrics['aggregate_relevant_hits']} / "
                f"{metrics['aggregate_top_3_slots']} "
                f"({metrics['aggregate_precision_at_3']:.2%})"
            ),
            "",
            "Cross-category Secondary Recall@3:",
        ]
    )

    per_case_by_id = {
        result["case_id"]: result for result in metrics["per_case_results"]
    }
    for case_id, knowledge_id in (
        ("EVAL-006", "KB-TEC-003"),
        ("EVAL-017", "KB-PAY-003"),
    ):
        found = knowledge_id in per_case_by_id[case_id]["secondary_found_ids"]
        lines.append(f"  {case_id} -> {knowledge_id}: {'found' if found else 'missed'}")

    lines.extend(["", "Per-case Top-3 Results:"])
    for result in metrics["per_case_results"]:
        secondary = ", ".join(result["secondary_kb_ids"]) or "none"
        found_secondary = ", ".join(result["secondary_found_ids"]) or "none"
        rank = result["primary_rank"] or "not found"
        lines.extend(
            [
                "",
                (
                    f"{result['case_id']} | difficulty={result['difficulty']} | "
                    f"category={result['expected_category']}"
                ),
                f"  Primary Gold: {result['primary_kb_id']}",
                f"  Secondary Gold: {secondary}",
            ]
        )
        for index, item in enumerate(result["top_results"], start=1):
            lines.append(
                f"  #{index} {item['kb_id']} | {item['title']} | "
                f"{item['similarity']:.6f}"
            )
        lines.append(f"  Primary Rank: {rank}")
        lines.append(f"  Secondary Found: {found_secondary}")

    lines.extend(
        [
            "",
            "Category Baseline vs Semantic Experiment:",
            (
                "  Category Primary Coverage: "
                f"{category_baseline['primary_coverage_rate']:.2%} "
                "(unranked, all same-category candidates)"
            ),
            (
                "  Category Secondary Coverage: "
                f"{category_baseline['secondary_coverage_rate']:.2%}"
            ),
            (
                "  Category Average Candidate Set Size: "
                f"{category_baseline['average_candidate_set_size']:.2f}"
            ),
            (
                "  Category Average Relevant Candidate Ratio: "
                f"{category_baseline['average_relevant_candidate_ratio']:.2%}"
            ),
            (
                "  Semantic Primary Hit@3: "
                f"{metrics['primary_hit_at_3_rate']:.2%} (ranked Top-3)"
            ),
            (
                "  Semantic Secondary Recall@3: "
                f"{metrics['secondary_recall_at_3']:.2%}"
            ),
            f"  Semantic Macro Precision@3: {metrics['macro_precision_at_3']:.2%}",
            "",
            "Interpretation note:",
            "  Category Primary Coverage and Semantic Primary Hit@3 are related but",
            "  not identical metrics. Category retrieval returns every article from",
            "  the Gold Category without ranking; semantic retrieval searches all 30",
            "  articles and returns only three ranked candidates.",
        ]
    )
    return "\n".join(lines)


def run_experiment() -> dict[str, Any]:
    cases = load_cases()
    validate_cases(cases, knowledge_items)

    load_dotenv(BACKEND_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. No embedding request was made."
        )

    client = genai.Client(api_key=api_key)
    document_vectors = embed_corpus(client, knowledge_items)
    query_vectors = embed_queries(client, cases)

    dimensions = {
        *(len(vector) for vector in document_vectors),
        *(len(vector) for vector in query_vectors),
    }
    if len(dimensions) != 1:
        raise RuntimeError("Query and document embeddings have inconsistent dimensions.")
    vector_dimension = dimensions.pop()

    rankings = {
        case["case_id"]: rank_knowledge(
            query_vector,
            knowledge_items,
            document_vectors,
        )
        for case, query_vector in zip(cases, query_vectors)
    }
    metrics = evaluate_rankings(cases, rankings)
    return {
        "metadata": build_metadata(
            vector_dimension,
            total_kb_documents=len(knowledge_items),
            evaluation_cases=len(cases),
        ),
        "category_baseline": evaluate_category_baseline(cases, knowledge_items),
        "metrics": metrics,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the experimental global semantic Top-3 evaluation."
    )
    parser.add_argument(
        "--json-output",
        type=Path,
        help="Optional path for saving metadata, rankings, and metrics as JSON.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    try:
        result = run_experiment()
    except Exception as error:
        print(
            "Semantic embedding experiment failed; no evaluation metrics were "
            f"produced.\nReason: {error}",
            file=sys.stderr,
        )
        raise SystemExit(1) from error

    print(
        format_report(
            result["metadata"],
            result["metrics"],
            result["category_baseline"],
        )
    )
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nJSON result saved to: {args.json_output}")


if __name__ == "__main__":
    main()
