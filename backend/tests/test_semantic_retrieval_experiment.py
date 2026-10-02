from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from evaluation.semantic_retrieval_experiment import (  # noqa: E402
    RankedKnowledge,
    cosine_similarity,
    evaluate_rankings,
    rank_knowledge,
)
from models import KnowledgeEntry  # noqa: E402


class SemanticRetrievalExperimentTests(unittest.TestCase):
    def test_cosine_similarity_identical_vectors_is_one(self):
        similarity = cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])

        self.assertAlmostEqual(similarity, 1.0)

    def test_ranker_sorts_synthetic_vectors_by_descending_similarity(self):
        articles = [
            KnowledgeEntry(id="A", title="A", category="Other", content="A"),
            KnowledgeEntry(id="B", title="B", category="Other", content="B"),
            KnowledgeEntry(id="C", title="C", category="Other", content="C"),
        ]
        vectors = [[1.0, 0.0], [0.8, 0.2], [0.0, 1.0]]

        ranked = rank_knowledge([1.0, 0.0], articles, vectors)

        self.assertEqual([result.kb_id for result in ranked], ["A", "B", "C"])
        self.assertGreater(ranked[0].similarity, ranked[1].similarity)
        self.assertGreater(ranked[1].similarity, ranked[2].similarity)

    def test_ranker_returns_at_most_three_results(self):
        articles = [
            KnowledgeEntry(
                id=f"KB-{index}",
                title=str(index),
                category="Other",
                content=str(index),
            )
            for index in range(5)
        ]
        vectors = [[1.0, float(index)] for index in range(5)]

        ranked = rank_knowledge([1.0, 0.0], articles, vectors)

        self.assertEqual(len(ranked), 3)

    def test_metric_calculation_for_known_rankings(self):
        cases = [
            {
                "case_id": "ONE",
                "difficulty": "easy",
                "expected_category": "Other",
                "primary_relevant_kb_ids": ["A"],
                "secondary_relevant_kb_ids": ["B"],
            },
            {
                "case_id": "TWO",
                "difficulty": "hard",
                "expected_category": "Other",
                "primary_relevant_kb_ids": ["C"],
                "secondary_relevant_kb_ids": [],
            },
        ]
        rankings = {
            "ONE": [
                RankedKnowledge("A", "A", 1.0),
                RankedKnowledge("B", "B", 0.9),
                RankedKnowledge("X", "X", 0.8),
            ],
            "TWO": [
                RankedKnowledge("X", "X", 1.0),
                RankedKnowledge("C", "C", 0.9),
                RankedKnowledge("Y", "Y", 0.8),
            ],
        }

        metrics = evaluate_rankings(cases, rankings)

        self.assertEqual(metrics["primary_hit_at_1_count"], 1)
        self.assertEqual(metrics["primary_hit_at_3_count"], 2)
        self.assertAlmostEqual(metrics["primary_hit_at_1_rate"], 0.5)
        self.assertAlmostEqual(metrics["primary_hit_at_3_rate"], 1.0)
        self.assertAlmostEqual(metrics["mrr_at_3"], 0.75)
        self.assertAlmostEqual(metrics["secondary_recall_at_3"], 1.0)
        self.assertAlmostEqual(metrics["macro_precision_at_3"], 0.5)
        self.assertEqual(metrics["aggregate_relevant_hits"], 3)
        self.assertEqual(metrics["aggregate_top_3_slots"], 6)


if __name__ == "__main__":
    unittest.main()
