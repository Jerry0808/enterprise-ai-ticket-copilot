import unittest
from unittest.mock import Mock
from uuid import uuid4

from sqlmodel import Session, create_engine, select

from document_rag_models import DocumentRagModel, DocumentRagDraft, KnowledgeChunk, KnowledgeDocument
from models import Ticket
from services.document_reply_service import (
    CitationValidationError, DraftRepresentations, InternalReply, generate_and_save_document_draft,
    generate_document_reply, validate_citations,
    CONDITIONAL_ACTION_POLICY,
)
from services.document_retrieval_service import RetrievedChunk, persist_retrieval
from services.document_workflow_service import document_context
from services.ticket_ai_workflow_service import ResolvedTicketAiConflict


class DocumentReplyTests(unittest.TestCase):
    def test_double_escaped_newlines_normalized_before_citation_separation(self):
        ticket = Ticket(subject="退款", description="第八個工作天", channel="web form")
        source = RetrievedChunk(str(uuid4()), str(uuid4()), "Policy", "2", "Refund", 1, 1,
                                "policy", .8, "S1", "核准後通常 5–10 個工作天。")
        for separator in (r"\n\n", r"\r\n\r\n", "\n\n"):
            with self.subTest(separator=separator):
                client = Mock()
                client.models.generate_content.return_value.parsed = InternalReply(
                    internal_reply=f"通常 5–10 個工作天。[S1]{separator}不能保證到帳日。")
                result = generate_document_reply(ticket, [source], client=client)
                self.assertEqual(result.internal_reply, "通常 5–10 個工作天。[S1]\n\n不能保證到帳日。")
                self.assertEqual(result.customer_reply, "通常 5–10 個工作天。\n\n不能保證到帳日。")
                client.models.generate_content.assert_called_once()

    def test_conditional_action_contract_covers_missing_proven_and_unconditional_rules(self):
        # Contract tests are not a semantic verifier of arbitrary model prose.
        for fragment in (
            "If any required prerequisite is not established",
            "do not state a definite future",
            "Only explicit ticket facts",
            "establish all prerequisites",
            "When a source has no prerequisite",
            "do not invent one",
            "5–10 business days after refund approval",
            "original payment method",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, CONDITIONAL_ACTION_POLICY)

    def test_four_action_scenarios_preserve_facts_and_policy_in_single_call(self):
        scenarios = (
            ("條件尚未確認", "需先確認資格才能查詢。", "需先確認資格，符合條件後才可查詢。[S1]"),
            ("已確認資格符合", "確認資格符合後可查詢。", "依已確認資格，可依流程查詢。[S1]"),
            ("如何查詢", "可在訂單頁查看物流。", "您可在訂單頁查看物流。[S1]"),
            ("退款已核准", "核准後退回原付款方式，通常 5–10 個工作天。", "退款核准後通常 5–10 個工作天退回原付款方式。[S1]"),
        )
        for facts, rule, reply in scenarios:
            with self.subTest(facts=facts):
                ticket = Ticket(subject="合成案件", description=facts, channel="web form")
                source = RetrievedChunk(str(uuid4()), str(uuid4()), "Policy", "2", "Action", 1, 1,
                                        "policy", .8, "S1", rule)
                client = Mock()
                client.models.generate_content.return_value.parsed = InternalReply(internal_reply=reply)
                result = generate_document_reply(ticket, [source], client=client)
                client.models.generate_content.assert_called_once()
                sent = client.models.generate_content.call_args.kwargs
                self.assertIn(CONDITIONAL_ACTION_POLICY, sent["config"]["system_instruction"])
                self.assertIn(facts, sent["contents"])
                self.assertIn(rule, sent["contents"])
                self.assertNotIn("[S1]", result.customer_reply)

    def test_unknown_labels_removed_but_malformed_labels_rejected(self):
        for value in ("規則。[Sx]", "規則。[S1, S2]"):
            with self.assertRaises(CitationValidationError):
                validate_citations(value, ["S1"])
        representations = validate_citations("通常五天 [S1], [S2]。\n\n若確認異常 [S2]，可查核。", ["S1", "S2"])
        self.assertEqual(representations.customer_reply, "通常五天。\n\n若確認異常，可查核。")
        self.assertEqual(validate_citations("資訊不足，需要確認。", ["S1"]).customer_reply, "資訊不足，需要確認。")
        result = validate_citations("核准後通常五天。[S1][S7]", ["S1", "S2", "S3", "S4", "S5"])
        self.assertEqual(result.internal_reply, "核准後通常五天。[S1]")
        self.assertEqual(result.customer_reply, "核准後通常五天。")
        self.assertEqual(validate_citations("需人工確認。[S7]", ["S1"]).internal_reply, "需人工確認。")

    def test_generation_boundary_redacts_ticket_and_document_and_separates_output(self):
        ticket = Ticket(subject="合成 test@example.com", description="電話 0912-345-678", channel="web form")
        source = RetrievedChunk(str(uuid4()), str(uuid4()), "Policy", "2", "Condition", 1, 1,
                                "policy", .8, "S1", "合成來源 contact@example.com；不得保證。")
        client = Mock()
        client.models.generate_content.return_value.parsed = InternalReply(internal_reply="需確認。[S1]")
        result = generate_document_reply(ticket, [source], client=client)
        outbound = client.models.generate_content.call_args.kwargs["contents"]
        self.assertNotIn("test@example.com", outbound)
        self.assertNotIn("contact@example.com", outbound)
        self.assertNotIn("0912-345-678", outbound)
        self.assertEqual(result.customer_reply, "需確認。")

    def test_draft_binds_old_run_and_unknown_label_is_not_persisted(self):
        engine = create_engine("sqlite://")
        Ticket.__table__.create(engine)
        DocumentRagModel.metadata.create_all(engine)
        with Session(engine) as session:
            ticket = Ticket(subject="合成", description="退款", channel="web form")
            doc = KnowledgeDocument(company="NovaShop", document_key="refund", title="退款", document_type="policy",
                                    filename="refund.pdf", version="2", file_hash="a"*64)
            session.add_all([ticket, doc]); session.commit()
            chunk = KnowledgeChunk(document_id=doc.id, chunk_index=0, page_start=1, page_end=1,
                section_title="前提", content="如核准才退款。", content_hash="b"*64, applicability="core", scope_note="fake")
            session.add(chunk); session.commit()
            ticket_id = ticket.id
            source = RetrievedChunk(str(chunk.id), str(doc.id), "退款", "2", "前提", 1, 1, "policy", .8, "S1", chunk.content)
        first = persist_retrieval(engine, ticket_id, [source], "a"*64, "b"*64)
        generate_and_save_document_draft(engine, ticket_id, first,
            generate=lambda ticket, sources: DraftRepresentations("如核准才退款。[S1]", "如核准才退款。"))
        second = persist_retrieval(engine, ticket_id, [source], "c"*64, "d"*64)
        with Session(engine) as session:
            context = document_context(session, ticket_id)
            self.assertEqual(context["retrieval_run_id"], str(first))
            self.assertNotEqual(context["retrieval_run_id"], str(second))
        with self.assertRaises(CitationValidationError):
            generate_and_save_document_draft(engine, ticket_id, second,
                generate=lambda ticket, sources: DraftRepresentations("退款。[Sx]", "退款。"))
        with Session(engine) as session:
            self.assertEqual(len(session.exec(select(DocumentRagDraft)).all()), 1)
            self.assertEqual(session.get(Ticket, ticket_id).status, "open")
            self.assertEqual(session.get(Ticket, ticket_id).final_response, "")
        generate_and_save_document_draft(engine, ticket_id, second,
            generate=lambda ticket, sources: DraftRepresentations("退款。[S1][S7]", "退款。"))
        with Session(engine) as session:
            self.assertEqual(len(session.exec(select(DocumentRagDraft)).all()), 2)
            context = document_context(session, ticket_id)
            self.assertEqual(context['internal_reply'], '退款。[S1]')
            self.assertEqual(context['retrieval_run_id'], str(second))
        def resolve_during_generation(ticket, sources):
            with Session(engine) as session:
                current = session.get(Ticket, ticket_id)
                current.status = "resolved"
                session.add(current); session.commit()
            return DraftRepresentations("如核准才退款。[S1]", "如核准才退款。")
        with self.assertRaises(ResolvedTicketAiConflict):
            generate_and_save_document_draft(engine, ticket_id, second, generate=resolve_during_generation)
        engine.dispose()
