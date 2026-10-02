from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from evaluation.evaluate_category_baseline import (  # noqa: E402
    load_cases,
    select_category_candidates,
    validate_cases,
)
from models import KnowledgeEntry  # noqa: E402
from seed_knowledge import knowledge_items  # noqa: E402


class RetrievalEvaluationTests(unittest.TestCase):
    def test_invalid_knowledge_reference_fails_validation(self):
        cases = copy.deepcopy(load_cases())
        cases[0]["primary_relevant_kb_ids"] = ["KB-DOES-NOT-EXIST"]

        with self.assertRaisesRegex(ValueError, "unknown KB ID"):
            validate_cases(cases, knowledge_items)

    def test_duplicate_case_id_fails_validation(self):
        cases = copy.deepcopy(load_cases())
        cases[1]["case_id"] = cases[0]["case_id"]

        with self.assertRaisesRegex(ValueError, "Duplicate case_id"):
            validate_cases(cases, knowledge_items)

    def test_candidate_selection_uses_exact_category(self):
        articles = [
            KnowledgeEntry(id="PAY", title="Payment", category="Payment", content="A"),
            KnowledgeEntry(id="PAY-LOWER", title="Lower", category="payment", content="B"),
            KnowledgeEntry(id="ACCOUNT", title="Account", category="Account", content="C"),
        ]

        candidates = select_category_candidates("Payment", articles)

        self.assertEqual([article.id for article in candidates], ["PAY"])


if __name__ == "__main__":
    unittest.main()
