from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from dotenv import load_dotenv
from google import genai
from google.genai import types


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from evaluation.evaluate_category_baseline import load_cases, validate_cases  # noqa: E402
from evaluation.semantic_retrieval_experiment import (  # noqa: E402
    RankedKnowledge,
    _extract_vectors,
    embed_corpus as embed_model_a_corpus,
    embed_queries as embed_model_a_queries,
    evaluate_rankings,
    rank_knowledge,
)
from models import KnowledgeEntry  # noqa: E402
from seed_knowledge import knowledge_items  # noqa: E402


MODEL_A = "gemini-embedding-001"
MODEL_B = "gemini-embedding-2"
OUTPUT_DIMENSIONALITY = 3072
TOP_K = 3


def build_model_b_query_text(case: dict[str, Any]) -> str:
    ticket_text = f"Subject: {case['subject']}\nDescription: {case['description']}"
    return f"task: search result | query: {ticket_text}"


def build_model_b_document_text(article: KnowledgeEntry) -> str:
    return f"title: {article.title} | text: {article.content}"


def build_separate_contents(texts: Sequence[str]) -> list[types.Content]:
    return [
        types.Content(parts=[types.Part.from_text(text=text)])
        for text in texts
    ]


def embed_model_b_corpus(
    client: genai.Client,
    articles: Sequence[KnowledgeEntry],
) -> list[list[float]]:
    response = client.models.embed_content(
        model=MODEL_B,
        contents=build_separate_contents(
            [build_model_b_document_text(article) for article in articles]
        ),
        config=types.EmbedContentConfig(
            output_dimensionality=OUTPUT_DIMENSIONALITY
        ),
    )
    return _extract_vectors(response, len(articles), "Embedding 2 Knowledge document")


def embed_model_b_queries(
    client: genai.Client,
    cases: Sequence[dict[str, Any]],
) -> list[list[float]]:
    response = client.models.embed_content(
        model=MODEL_B,
        contents=build_separate_contents(
            [build_model_b_query_text(case) for case in cases]
        ),
        config=types.EmbedContentConfig(
            output_dimensionality=OUTPUT_DIMENSIONALITY
        ),
    )
    return _extract_vectors(response, len(cases), "Embedding 2 Ticket query")


def build_rankings(
    cases: Sequence[dict[str, Any]],
    query_vectors: Sequence[Sequence[float]],
    document_vectors: Sequence[Sequence[float]],
) -> dict[str, list[RankedKnowledge]]:
    if len(cases) != len(query_vectors):
        raise RuntimeError("Each evaluation Ticket must have exactly one query vector.")
    return {
        case["case_id"]: rank_knowledge(
            query_vector,
            knowledge_items,
            document_vectors,
            top_k=TOP_K,
        )
        for case, query_vector in zip(cases, query_vectors)
    }


def validate_dimensions(
    model_name: str,
    document_vectors: Sequence[Sequence[float]],
    query_vectors: Sequence[Sequence[float]],
) -> int:
    dimensions = {
        *(len(vector) for vector in document_vectors),
        *(len(vector) for vector in query_vectors),
    }
    if dimensions != {OUTPUT_DIMENSIONALITY}:
        raise RuntimeError(
            f"{model_name} returned dimensions {sorted(dimensions)}; "
            f"expected only {OUTPUT_DIMENSIONALITY}."
        )
    return OUTPUT_DIMENSIONALITY


def classify_case_delta(
    model_a_result: dict[str, Any],
    model_b_result: dict[str, Any],
) -> str:
    missing_rank = TOP_K + 1
    model_a_rank = model_a_result["primary_rank"] or missing_rank
    model_b_rank = model_b_result["primary_rank"] or missing_rank
    if model_b_rank < model_a_rank:
        return "IMPROVED"
    if model_b_rank > model_a_rank:
        return "REGRESSED"

    model_a_secondary = len(model_a_result["secondary_found_ids"])
    model_b_secondary = len(model_b_result["secondary_found_ids"])
    if model_b_secondary > model_a_secondary:
        return "IMPROVED"
    if model_b_secondary < model_a_secondary:
        return "REGRESSED"
    return "UNCHANGED"


def compare_per_case(
    model_a_metrics: dict[str, Any],
    model_b_metrics: dict[str, Any],
) -> list[dict[str, Any]]:
    model_a_by_case = {
        result["case_id"]: result for result in model_a_metrics["per_case_results"]
    }
    model_b_by_case = {
        result["case_id"]: result for result in model_b_metrics["per_case_results"]
    }
    if model_a_by_case.keys() != model_b_by_case.keys():
        raise RuntimeError("Model A and Model B evaluated different case sets.")

    comparisons = []
    for case_id in model_a_by_case:
        model_a_result = model_a_by_case[case_id]
        model_b_result = model_b_by_case[case_id]
        comparisons.append(
            {
                "case_id": case_id,
                "classification": classify_case_delta(
                    model_a_result,
                    model_b_result,
                ),
                "model_a": model_a_result,
                "model_b": model_b_result,
            }
        )
    return comparisons


def metric_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "primary_hit_at_1_count": metrics["primary_hit_at_1_count"],
        "primary_hit_at_1_rate": metrics["primary_hit_at_1_rate"],
        "primary_hit_at_3_count": metrics["primary_hit_at_3_count"],
        "primary_hit_at_3_rate": metrics["primary_hit_at_3_rate"],
        "mrr_at_3": metrics["mrr_at_3"],
        "secondary_found": metrics["secondary_found"],
        "secondary_total": metrics["secondary_total"],
        "secondary_recall_at_3": metrics["secondary_recall_at_3"],
        "macro_precision_at_3": metrics["macro_precision_at_3"],
        "aggregate_relevant_hits": metrics["aggregate_relevant_hits"],
        "aggregate_top_3_slots": metrics["aggregate_top_3_slots"],
        "aggregate_precision_at_3": metrics["aggregate_precision_at_3"],
    }


def run_comparison() -> dict[str, Any]:
    cases = load_cases()
    validate_cases(cases, knowledge_items)

    load_dotenv(BACKEND_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured. No request was made.")

    client = genai.Client(api_key=api_key)

    model_a_document_vectors = embed_model_a_corpus(client, knowledge_items)
    model_a_query_vectors = embed_model_a_queries(client, cases)
    validate_dimensions(MODEL_A, model_a_document_vectors, model_a_query_vectors)
    model_a_rankings = build_rankings(
        cases,
        model_a_query_vectors,
        model_a_document_vectors,
    )
    model_a_metrics = evaluate_rankings(cases, model_a_rankings)

    model_b_document_vectors = embed_model_b_corpus(client, knowledge_items)
    model_b_query_vectors = embed_model_b_queries(client, cases)
    validate_dimensions(MODEL_B, model_b_document_vectors, model_b_query_vectors)
    model_b_rankings = build_rankings(
        cases,
        model_b_query_vectors,
        model_b_document_vectors,
    )
    model_b_metrics = evaluate_rankings(cases, model_b_rankings)

    comparisons = compare_per_case(model_a_metrics, model_b_metrics)
    counts = {
        label: sum(
            comparison["classification"] == label for comparison in comparisons
        )
        for label in ("IMPROVED", "UNCHANGED", "REGRESSED")
    }
    return {
        "metadata": {
            "provider": "Google Gemini Developer API",
            "google_genai_sdk_version": importlib.metadata.version("google-genai"),
            "model_a": MODEL_A,
            "model_b": MODEL_B,
            "output_vector_dimension": OUTPUT_DIMENSIONALITY,
            "model_a_query_mode": "EmbedContentConfig task_type=RETRIEVAL_QUERY",
            "model_a_document_mode": "EmbedContentConfig task_type=RETRIEVAL_DOCUMENT",
            "model_b_query_format": (
                "task: search result | query: Subject: {subject}\\n"
                "Description: {description}"
            ),
            "model_b_document_format": "title: {title} | text: {content}",
            "model_b_task_type_parameter_used": False,
            "similarity": "cosine similarity (Python standard library)",
            "top_k": TOP_K,
            "knowledge_documents": len(knowledge_items),
            "evaluation_cases": len(cases),
            "model_a_api_requests": 2,
            "model_b_api_requests": 2,
            "total_api_requests": 4,
            "request_mode": (
                "Standard synchronous API with each input wrapped in its own Content; "
                "not offline Batch API"
            ),
            "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        },
        "model_a": {
            "metrics": metric_summary(model_a_metrics),
            "per_case_results": model_a_metrics["per_case_results"],
        },
        "model_b": {
            "metrics": metric_summary(model_b_metrics),
            "per_case_results": model_b_metrics["per_case_results"],
        },
        "comparisons": comparisons,
        "classification_counts": counts,
    }


def _rank_label(rank: int | None) -> str:
    return str(rank) if rank is not None else "not found"


def format_report(result: dict[str, Any]) -> str:
    metadata = result["metadata"]
    model_a = result["model_a"]["metrics"]
    model_b = result["model_b"]["metrics"]
    lines = ["EMBEDDING MODEL A/B EVALUATION", "", "Metadata:"]
    lines.extend(f"  {key}: {value}" for key, value in metadata.items())

    lines.extend(["", "Metric Comparison:"])
    metric_rows = (
        ("Primary Hit@1", "primary_hit_at_1_count", "primary_hit_at_1_rate"),
        ("Primary Hit@3", "primary_hit_at_3_count", "primary_hit_at_3_rate"),
        ("Secondary Recall@3", "secondary_found", "secondary_recall_at_3"),
    )
    for label, count_key, rate_key in metric_rows:
        denominator = (
            20 if label.startswith("Primary") else model_a["secondary_total"]
        )
        lines.append(
            f"  {label}: A={model_a[count_key]}/{denominator} "
            f"({model_a[rate_key]:.2%}) | B={model_b[count_key]}/{denominator} "
            f"({model_b[rate_key]:.2%})"
        )
    lines.extend(
        [
            f"  MRR@3: A={model_a['mrr_at_3']:.4f} | B={model_b['mrr_at_3']:.4f}",
            (
                "  Macro Precision@3: "
                f"A={model_a['macro_precision_at_3']:.2%} | "
                f"B={model_b['macro_precision_at_3']:.2%}"
            ),
            (
                "  Aggregate Precision@3: "
                f"A={model_a['aggregate_relevant_hits']}/"
                f"{model_a['aggregate_top_3_slots']} "
                f"({model_a['aggregate_precision_at_3']:.2%}) | "
                f"B={model_b['aggregate_relevant_hits']}/"
                f"{model_b['aggregate_top_3_slots']} "
                f"({model_b['aggregate_precision_at_3']:.2%})"
            ),
            "",
            "Per-case Comparison:",
        ]
    )

    for comparison in result["comparisons"]:
        model_a_case = comparison["model_a"]
        model_b_case = comparison["model_b"]
        lines.extend(
            [
                "",
                f"{comparison['case_id']} | {comparison['classification']}",
                (
                    "  Primary rank: "
                    f"A={_rank_label(model_a_case['primary_rank'])} | "
                    f"B={_rank_label(model_b_case['primary_rank'])}"
                ),
                (
                    "  Secondary found: "
                    f"A={model_a_case['secondary_found_ids'] or 'none'} | "
                    f"B={model_b_case['secondary_found_ids'] or 'none'}"
                ),
                "  Model A Top-3:",
            ]
        )
        for index, item in enumerate(model_a_case["top_results"], start=1):
            lines.append(
                f"    #{index} {item['kb_id']} | {item['title']} | "
                f"{item['similarity']:.6f}"
            )
        lines.append("  Model B Top-3:")
        for index, item in enumerate(model_b_case["top_results"], start=1):
            lines.append(
                f"    #{index} {item['kb_id']} | {item['title']} | "
                f"{item['similarity']:.6f}"
            )

    counts = result["classification_counts"]
    lines.extend(
        [
            "",
            "Case Delta Summary:",
            f"  IMPROVED: {counts['IMPROVED']}",
            f"  UNCHANGED: {counts['UNCHANGED']}",
            f"  REGRESSED: {counts['REGRESSED']}",
            "",
            "Note: raw cosine scores are not compared across models because the",
            "two models use incompatible embedding spaces. Case classification uses",
            "Primary rank first, then Secondary retrieval when Primary rank is equal.",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare gemini-embedding-001 and gemini-embedding-2 on Retrieval Evaluation Dataset v1."
    )
    parser.add_argument(
        "--json-output",
        type=Path,
        help="Optional path for saving the complete experimental result as JSON.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    try:
        result = run_comparison()
    except Exception as error:
        print(
            "Embedding model A/B evaluation failed; no comparison was produced.\n"
            f"Reason: {error}",
            file=sys.stderr,
        )
        raise SystemExit(1) from error

    print(format_report(result))
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nJSON result saved to: {args.json_output}")


if __name__ == "__main__":
    main()
