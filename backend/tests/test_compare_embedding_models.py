from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from evaluation.compare_embedding_models import (  # noqa: E402
    build_model_b_document_text,
    build_model_b_query_text,
    build_separate_contents,
    classify_case_delta,
)
from models import KnowledgeEntry  # noqa: E402


class EmbeddingModelComparisonTests(unittest.TestCase):
    def test_model_b_uses_official_asymmetric_text_formats(self):
        case = {"subject": "付款失敗", "description": "信用卡無法付款"}
        article = KnowledgeEntry(
            id="KB-PAY-001",
            title="付款排查",
            category="Payment",
            content="確認付款方式。",
        )

        self.assertEqual(
            build_model_b_query_text(case),
            "task: search result | query: Subject: 付款失敗\n"
            "Description: 信用卡無法付款",
        )
        self.assertEqual(
            build_model_b_document_text(article),
            "title: 付款排查 | text: 確認付款方式。",
        )

    def test_each_model_b_input_is_wrapped_in_a_separate_content(self):
        contents = build_separate_contents(["first", "second"])

        self.assertEqual(len(contents), 2)
        self.assertEqual(contents[0].parts[0].text, "first")
        self.assertEqual(contents[1].parts[0].text, "second")

    def test_case_delta_prioritizes_primary_rank_then_secondary(self):
        def result(rank, secondary):
            return {"primary_rank": rank, "secondary_found_ids": secondary}

        self.assertEqual(
            classify_case_delta(result(3, []), result(1, [])),
            "IMPROVED",
        )
        self.assertEqual(
            classify_case_delta(result(1, []), result(2, ["KB-X"])),
            "REGRESSED",
        )
        self.assertEqual(
            classify_case_delta(result(1, []), result(1, ["KB-X"])),
            "IMPROVED",
        )
        self.assertEqual(
            classify_case_delta(result(1, ["KB-X"]), result(1, [])),
            "REGRESSED",
        )
        self.assertEqual(
            classify_case_delta(result(1, ["KB-X"]), result(1, ["KB-X"])),
            "UNCHANGED",
        )


if __name__ == "__main__":
    unittest.main()
