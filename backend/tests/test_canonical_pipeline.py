"""Canonical ownership, insufficiency and exact cross-page provenance contracts."""
import copy
import json
import unittest
from pathlib import Path

from knowledge_corpus import canonical_pipeline as pipeline
from knowledge_corpus.build_novashop_corpus import load_canonical_articles, digest


class CanonicalPipelineTests(unittest.TestCase):
    def test_retained_rules_equal_legacy_except_explicit_context_removals(self):
        legacy = {x["id"]: x["content"] for x in load_canonical_articles()}
        edits = {
            "KB-ACC-002": [("客服人員應確認登入信箱、帳號狀態與目前驗證方式；若企業帳號使用 SSO，應引導客戶使用組織指定的 SSO 入口，因一般密碼重設不一定會改變企業登入憑證。", "客服人員應確認登入信箱、帳號狀態與目前驗證方式。"), ("，或無法判斷 SSO 設定", "")],
            "KB-ACC-003": [("；企業管理帳號可能需由組織管理員處理", ""), ("、帳號使用 SSO", "")],
            "KB-TEC-001": [("應用程式可正常開啟與登入", "網站可正常開啟與登入"), ("、權限不足或方案差異", "或權限不足")],
            "KB-TEC-003": [("、鎖定或 SSO 憑證問題", "或鎖定問題")],
            "KB-TEC-004": [("應用程式顯示離線", "網站顯示離線")],
            "KB-GEN-001": [("產品、方案、地區與政策版本", "產品、地區與政策版本")],
        }
        data = pipeline.load_source()
        retained = {}
        for document in data["documents"]:
            if document["document_type"] == "sop":
                for section in document["sections"]:
                    for paragraph in section["paragraphs"]:
                        kb = paragraph["legacy_kb_ids"][0]
                        expected = legacy[kb]
                        for old, new in edits.get(kb, []):
                            self.assertIn(old, expected)
                            expected = expected.replace(old, new)
                        self.assertEqual(paragraph["text"], expected, kb)
                        retained[kb] = paragraph["text"]
        for document in data["documents"]:
            if document["document_type"] == "policy":
                for section in document["sections"]:
                    for paragraph in section["paragraphs"]:
                        kb = paragraph["legacy_kb_ids"][0]
                        self.assertIn(paragraph["text"], retained[kb])

    def test_all_legacy_classified_and_unapproved_capabilities_excluded(self):
        data = pipeline.load_source()
        classified = {x["knowledge_id"]: x["status"] for x in data["legacy_classification"]}
        self.assertEqual(set(classified), {x["id"] for x in load_canonical_articles()})
        excluded = {"KB-TEC-002", "KB-TEC-005", "KB-REF-003", "KB-REF-004", "KB-GEN-004", "KB-GEN-003", "KB-GEN-002", "KB-OTH-001"}
        used = {kb for d in data["documents"] for s in d["sections"] for p in s["paragraphs"] for kb in p["legacy_kb_ids"]}
        self.assertFalse(used & excluded)
        self.assertTrue(all(classified[x] == "LEGACY_ONLY" for x in excluded))
        body = "".join(p["text"] for d in data["documents"] for s in d["sections"] for p in s["paragraphs"] if p["legacy_kb_ids"])
        for old_context in ("SSO", "組織管理員", "方案差異", "企業報價"):
            self.assertNotIn(old_context, body)
        self.assertIn("通常為 5 至 10 個工作天", body)

    def test_registry_resolves_unique_owning_paragraph_without_duplicate_rule_text(self):
        data = pipeline.load_source()
        registry = pipeline.registry(data)
        self.assertEqual(registry["source_precedence"], ["AUTHORITATIVE_POLICY", "INTERNAL_SOP", "DERIVED_GUIDANCE"])
        for rule in registry["rules"]:
            value = data
            for key in rule["rule_text_ref"].split("/")[1:]:
                value = value[int(key)] if isinstance(value, list) else value[key]
            self.assertEqual(digest(value.encode()), rule["text_hash"])
            self.assertNotIn("rule_text", rule)
        self.assertEqual(len({x["policy_rule_id"] for x in registry["rules"]}), len(registry["rules"]))

    def test_multifile_policy_structure_not_one_legacy_article_per_section(self):
        data = pipeline.load_source()
        sections = [s for d in data["documents"] for s in d["sections"]]
        self.assertNotEqual(len(sections), 24)
        self.assertTrue(any(len({kb for p in s["paragraphs"] for kb in p["legacy_kb_ids"]}) > 1 for s in sections))

    def test_cross_page_offsets_and_multi_paragraph_body_are_exact(self):
        doc = {"document_key": "sample", "sections": [{"section_key": "sample.rules", "title": "規則", "category": "Payment",
               "paragraphs": [{"rule_id": "R1", "text": "若狀態不明，先確認。", "legacy_kb_ids": [], "authority_level": "INTERNAL_SOP"},
                              {"rule_id": "R2", "text": "不得保證日期。", "legacy_kb_ids": [], "authority_level": "INTERNAL_SOP"}]}]}
        pages = [{"page_number": 1, "text": "[NS:sample.rules]\n若狀態不明，先確認。\nNovaShop | sample | 2 | p.1"},
                 {"page_number": 2, "text": "不得保證日期。\n[/NS:sample.rules]\nNovaShop | sample | 2 | p.2"}]
        sections = pipeline.locate_sections(pages, doc, "2")
        self.assertEqual((sections[0]["page_start"], sections[0]["page_end"]), (1, 2))
        self.assertEqual(sections[0]["text"], "若狀態不明，先確認。\n不得保證日期。")
        for span in sections[0]["source_spans"]:
            self.assertEqual(sections[0]["text"][span["body_start"]:span["body_end"]], pages[span["page"] - 1]["text"][span["start"]:span["end"]])
        corrupted = copy.deepcopy(pages)
        corrupted[1]["text"] = corrupted[1]["text"].replace("不得", "可以")
        with self.assertRaises(ValueError):
            pipeline.locate_sections(corrupted, doc, "2")

    def test_split_chunks_reconstruct_complete_original_conditions_without_cross_section_merge(self):
        text = ("若已完成核對且狀態仍異常，才交由支援確認，不得保證處理時間。\n\n" * 60)
        chunks = pipeline.section_chunks(text, threshold=1000, overlap_limit=120)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(text[x["core_start"]:x["core_end"]] for x in chunks), text)
        self.assertTrue(all(x["content"] == text[x["source_start"]:x["source_end"]] for x in chunks))

    def test_evaluation_targets_actual_owned_rules_and_five_insufficient_cases(self):
        data = pipeline.load_source()
        rules = {x["policy_rule_id"] for x in pipeline.registry(data)["rules"]}
        path = Path(__file__).resolve().parents[1] / "evaluation/document_rag_v2_cases.json"
        cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
        self.assertEqual(len([c for c in cases if c["case_id"].startswith("INSUFF-")]), 5)
        for case in cases:
            for source in case["necessary_sources"] + case["optional_secondary_sources"]:
                if source["policy_rule_id"] is not None:
                    self.assertIn(source["policy_rule_id"], rules)
            if case["case_id"].startswith("INSUFF-"):
                self.assertEqual(case["expected_behavior"], "knowledge_insufficient_human_review")
                self.assertTrue(case["excluded_from_positive_retrieval_metrics"])


if __name__ == "__main__":
    unittest.main()
