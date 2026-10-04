import copy
import json
import unittest
from unittest.mock import patch

from sqlmodel import Session, create_engine, select

from document_rag_models import DocumentRagModel, KnowledgeChunk, KnowledgeDocument
from services.document_corpus_service import (
    activate_corpus, embed_corpus, import_corpus, sha256,
)


class DocumentCorpusTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        DocumentRagModel.metadata.create_all(self.engine)
        content = "退款核准後通常需要 5 至 10 個工作天；不得保證入帳日期。"
        self.data = {"schema_version": "canonical_chunks_v2", "company": "NovaShop", "version": "2.0.0",
            "documents": [{"document_key": "refund", "title": "退款政策", "document_type": "policy",
                           "filename": "refund.pdf", "version": "2.0.0", "file_hash": "a" * 64}],
            "chunks": [{"chunk_id": "b" * 64, "document_key": "refund", "document_title": "退款政策",
                        "version": "2.0.0", "pdf_hash": "a" * 64, "content": content,
                        "content_sha256": sha256(content.encode()), "section_title": "退款時間",
                        "source_spans": [{"page": 1, "start": 0, "end": len(content)}],
                        "page_start": 1, "page_end": 1}]}

    def tearDown(self):
        self.engine.dispose()

    def payload(self, data=None):
        return json.dumps(data or self.data, ensure_ascii=False).encode()

    def test_idempotent_import_immutable_version_and_inactive(self):
        self.assertEqual(import_corpus(self.engine, self.payload()), {"created_documents": 1, "created_chunks": 1})
        self.assertEqual(import_corpus(self.engine, self.payload()), {"created_documents": 0, "created_chunks": 0})
        changed = copy.deepcopy(self.data)
        changed["documents"][0]["file_hash"] = changed["chunks"][0]["pdf_hash"] = "c" * 64
        with self.assertRaises(ValueError):
            import_corpus(self.engine, self.payload(changed))
        with Session(self.engine) as session:
            self.assertFalse(session.exec(select(KnowledgeDocument)).one().is_active)

    def test_incomplete_cannot_activate_resume_skips_valid(self):
        import_corpus(self.engine, self.payload())
        with self.assertRaises(ValueError):
            activate_corpus(self.engine)
        calls = []
        def provider(text):
            calls.append(text)
            return [1.] + [0.] * 3071
        self.assertEqual(embed_corpus(self.engine, provider)["succeeded"], 1)
        self.assertEqual(embed_corpus(self.engine, provider)["skipped"], 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(activate_corpus(self.engine), 1)
        with Session(self.engine) as session:
            chunk = session.exec(select(KnowledgeChunk)).one()
            self.assertEqual(chunk.content, self.data["chunks"][0]["content"])
            self.assertEqual(chunk.embedding_input_hash, sha256(calls[0].encode()))
            chunk.embedding_input_hash = "invalid"
            session.add(chunk)
            session.commit()
        self.assertEqual(embed_corpus(self.engine, provider)["succeeded"], 1)
        self.assertEqual(len(calls), 2)

    def test_failure_no_retry_or_activation(self):
        import_corpus(self.engine, self.payload())
        calls = []
        def fail(text):
            calls.append(text)
            raise RuntimeError("fake-private-provider-payload")
        result = embed_corpus(self.engine, fail)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("fake-private", str(result))
        with self.assertRaises(ValueError):
            activate_corpus(self.engine)

    def test_changed_content_hash_rejected_before_insert(self):
        self.data["chunks"][0]["content"] = "tampered"
        with self.assertRaises(ValueError):
            import_corpus(self.engine, self.payload())
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(KnowledgeDocument)).all()), 0)

    def test_new_version_coexists_without_silent_overwrite(self):
        import_corpus(self.engine, self.payload())
        changed = copy.deepcopy(self.data)
        changed["version"] = changed["documents"][0]["version"] = changed["chunks"][0]["version"] = "3.0.0"
        changed["documents"][0]["file_hash"] = changed["chunks"][0]["pdf_hash"] = "c" * 64
        changed["chunks"][0]["chunk_id"] = "e" * 64
        import_corpus(self.engine, self.payload(changed))
        with Session(self.engine) as session:
            self.assertEqual(len(session.exec(select(KnowledgeDocument)).all()), 2)
            self.assertEqual(len(session.exec(select(KnowledgeChunk)).all()), 2)
            self.assertTrue(all(not d.is_active for d in session.exec(select(KnowledgeDocument)).all()))

    def test_partial_success_resume_only_missing_chunk(self):
        second = copy.deepcopy(self.data["chunks"][0])
        second["chunk_id"] = "c" * 64
        self.data["chunks"].append(second)
        import_corpus(self.engine, self.payload())
        calls = []
        def partial(text):
            calls.append(text)
            if len(calls) == 2:
                raise RuntimeError("fake outage")
            return [1.] + [0.] * 3071
        self.assertEqual(embed_corpus(self.engine, partial)["succeeded"], 1)
        with self.assertRaises(ValueError):
            activate_corpus(self.engine)
        result = embed_corpus(self.engine, lambda text: [1.] + [0.] * 3071)
        self.assertEqual((result["skipped"], result["attempted"], result["succeeded"]), (1, 1, 1))
        self.assertEqual(activate_corpus(self.engine), 1)

    def test_document_privacy_boundary_and_fail_closed(self):
        self.data["chunks"][0]["content"] = "合成聯絡資料：fake@example.com；0912-345-678。"
        self.data["chunks"][0]["content_sha256"] = sha256(self.data["chunks"][0]["content"].encode())
        import_corpus(self.engine, self.payload())
        calls = []
        def provider(text):
            calls.append(text)
            return [1.] + [0.] * 3071
        with patch("services.document_corpus_service.prepare_document_for_external_ai", side_effect=RuntimeError("fake secret")):
            self.assertEqual(embed_corpus(self.engine, provider)["failed"], 1)
        self.assertEqual(calls, [])
        self.assertEqual(embed_corpus(self.engine, provider)["succeeded"], 1)
        self.assertNotIn("fake@example.com", calls[0])
        self.assertNotIn("0912-345-678", calls[0])
        with Session(self.engine) as session:
            self.assertIn("fake@example.com", session.exec(select(KnowledgeChunk)).one().content)
