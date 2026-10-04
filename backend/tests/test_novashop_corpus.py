"""Offline corpus mapping contracts; no document packages or external services."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from knowledge_corpus import build_novashop_corpus as corpus


class NovaShopCorpusTests(unittest.TestCase):
    def setUp(self):
        self.articles = corpus.load_canonical_articles()
        self.spec = corpus.load_spec()
        self.documents = corpus.map_documents(self.articles, self.spec)

    def test_thirty_articles_map_once_with_exact_source_content(self):
        sections = [section for doc in self.documents for section in doc["sections"]]
        self.assertEqual(len(self.documents), 6)
        self.assertEqual(len(sections), 30)
        self.assertEqual({section["id"] for section in sections}, {item["id"] for item in self.articles})
        for source in self.articles:
            section = next(item for item in sections if item["id"] == source["id"])
            self.assertEqual(section["content"], source["content"])
            self.assertEqual(section["title"], source["title"])

    def test_gold_and_quality_references_are_all_mapped_without_changes(self):
        mapped = {section["id"] for doc in self.documents for section in doc["sections"]}
        evaluation = corpus.ROOT / "backend" / "evaluation"
        gold = json.loads((evaluation / "retrieval_cases.json").read_text(encoding="utf-8"))
        quality = json.loads((evaluation / "grounded_reply_quality_cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(gold), 20)
        for case in gold:
            self.assertTrue(set(case["primary_relevant_kb_ids"] + case["secondary_relevant_kb_ids"]).issubset(mapped))
        for case in quality:
            self.assertTrue(set(case["knowledge_ids"]).issubset(mapped))

    def test_legacy_scope_is_explicit_not_an_invented_feature(self):
        scopes = self.spec["compatibility_overrides"]
        self.assertEqual(scopes["KB-GEN-003"]["applicability"], "legacy_evaluation_only")
        self.assertEqual(scopes["KB-ACC-002"]["applicability"], "mixed_legacy_context")
        self.assertEqual(scopes["KB-OTH-002"]["applicability"], "internal_agent_only")
        self.assertIsNone(self.spec["effective_date"])
        self.assertIn("synthetic", self.spec["status"])

    def test_missing_duplicate_and_unknown_mappings_are_rejected(self):
        for kind in ("missing", "duplicate", "unknown", "path"):
            spec = json.loads(json.dumps(self.spec))
            if kind == "missing":
                spec["documents"][0]["kb_prefixes"] = ["NONE"]
            elif kind == "duplicate":
                spec["documents"][1]["kb_prefixes"].append("KB-PAY-")
            elif kind == "unknown":
                spec["compatibility_overrides"]["KB-UNKNOWN"] = {}
            else:
                spec["documents"][0]["filename"] = "../unsafe.pdf"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                corpus.map_documents(self.articles, spec)

    def test_parser_rejects_executable_seed_expressions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad_seed.py"
            path.write_text("knowledge_items = [__import__('os').system('unsafe')]", encoding="utf-8")
            with self.assertRaises(ValueError):
                corpus.load_canonical_articles(path)

    def test_clean_import_does_not_load_database_models_or_providers(self):
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "import sys; from knowledge_corpus import build_novashop_corpus as c; c.load_canonical_articles(); assert not {'database','models','google.genai','seed_knowledge'}.intersection(sys.modules)"],
                                cwd=corpus.ROOT / "backend", capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        tree = ast.parse(Path(corpus.__file__).read_text(encoding="utf-8"))
        imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertFalse({"database", "models", "services.llm_service", "seed_knowledge"}.intersection(imports))
