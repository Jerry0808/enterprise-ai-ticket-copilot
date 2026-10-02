"""Verify production SDK inputs without accessing the application database.

Default: spy-only responses, zero network calls. --real-call first runs the
complete local preflight, then delegates unchanged arguments to the real SDK.
Only boolean evidence is retained or printed; provider errors are never printed.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


BACKEND_DIR = Path(__file__).resolve().parent
PLACEHOLDERS = ("[EMAIL_1]", "[PHONE_1]", "[TW_ID_1]", "[CREDIT_CARD_1]")


class BoundaryVerificationError(RuntimeError):
    """Contains no payload or personal information."""


def load_synthetic_fixture() -> tuple[str, str, tuple[str, ...]]:
    """Read test constants without importing the test app or its DB engine."""
    tree = ast.parse((BACKEND_DIR / "tests/test_pii_redaction.py").read_text(encoding="utf-8"))
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    fields = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in classes["PiiExternalAiBoundaryTests"].body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    methods = {
        node.name: node
        for node in classes["PiiRedactionServiceTests"].body
        if isinstance(node, ast.FunctionDef)
    }
    cases = (
        ("test_email_address_uses_typed_placeholder", "請寄到 "),
        ("test_taiwan_mobile_uses_typed_placeholder", "請聯絡 "),
        ("test_valid_taiwan_national_id_requires_checksum", "測試身分證 "),
        ("test_valid_credit_card_candidate_requires_luhn", "測試卡號 "),
    )
    raw_values = []
    for method, prefix in cases:
        call = next(
            node for node in ast.walk(methods[method])
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute) and node.func.attr == "redact"
        )
        text = ast.literal_eval(call.args[0])
        if not text.startswith(prefix):
            raise BoundaryVerificationError("Synthetic fixture format changed")
        raw_values.append(text.removeprefix(prefix))
    return fields["SUBJECT"], fields["DESCRIPTION"], tuple(raw_values)


def verify_text(
    text: object, raw_values: tuple[str, ...], *, require_placeholders: bool,
    any_placeholder_index: bool = False,
) -> dict[str, bool]:
    if not isinstance(text, str):
        raise BoundaryVerificationError("Unexpected SDK contents format")
    # Also block separator-free representations of the same synthetic values.
    compact_text = text.replace(" ", "").replace("-", "")
    raw_found = any(
        value in text or value.replace(" ", "").replace("-", "") in compact_text
        for value in raw_values
    )
    placeholders_present = all(
        bool(re.search(re.escape(value[:-2]) + r"[1-9]\d*\]", text))
        if any_placeholder_index else value in text
        for value in PLACEHOLDERS
    )
    if raw_found or (require_placeholders and not placeholders_present):
        raise BoundaryVerificationError("Unsafe or incomplete SDK payload")
    return {"raw_pii_found": raw_found, "typed_placeholders_present": placeholders_present}


def run_verification(*, real_call: bool = False) -> dict[str, dict[str, bool]]:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
    # SDK construction requires a key even when every transport call is intercepted.
    # This fallback is restricted to dry-run and is never used for a real request.
    if not real_call and not os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
        os.environ["GEMINI_API_KEY"] = "spy-only-no-network"

    from sqlmodel import Session, SQLModel, create_engine
    from models import KnowledgeEntry, Ticket
    from services import llm_service
    from services.semantic_retrieval_service import (
        DOCUMENT_TASK_TYPE, EMBEDDING_DIMENSION, EMBEDDING_MODEL,
        QUERY_TASK_TYPE, SemanticRetrievalService,
    )
    from services.ticket_ai_workflow_service import (
        analyze_and_persist_ticket, generate_and_persist_reply,
        link_and_verify_knowledge, retrieve_ranked_knowledge,
    )

    subject, description, raw_values = load_synthetic_fixture()
    evidence: dict[str, dict[str, bool]] = {}
    original_generate = llm_service.client.models.generate_content
    original_embed = llm_service.client.models.embed_content
    knowledge = KnowledgeEntry(
        id="KB-BOUNDARY-VERIFY", title="退款查詢驗證知識",
        category="Refund", content="Verify refund status before promising an arrival date.",
    )

    def generate_spy(*args, **kwargs):
        schema = kwargs.get("config", {}).get("response_schema")
        stage = "AI Analysis" if schema is llm_service.TicketAnalysis else "Grounded Reply"
        if schema not in (llm_service.TicketAnalysis, llm_service.SuggestedReply):
            raise BoundaryVerificationError("Unexpected generation schema")
        result = verify_text(kwargs.get("contents"), raw_values, require_placeholders=True)
        if stage == "Grounded Reply":
            prompt = kwargs["contents"]
            result["knowledge_context_present"] = all(
                value in prompt for value in (knowledge.id, knowledge.title, knowledge.content)
            )
            # Check the summary section independently of subject/description.
            summary_section = prompt.split("Summary: ", 1)[1].split("\nCategory:", 1)[0]
            # Redaction numbers occurrences across subject, description, summary.
            # Repeated PII in summary therefore has later indices, not necessarily 1.
            verify_text(summary_section, raw_values, require_placeholders=True, any_placeholder_index=True)
            result["summary_redacted"] = True
            if not result["knowledge_context_present"]:
                raise BoundaryVerificationError("Missing knowledge context")
        evidence[stage] = result
        if real_call:
            return original_generate(*args, **kwargs)
        if stage == "AI Analysis":
            return SimpleNamespace(parsed=llm_service.TicketAnalysis(
                summary="合成退款問題摘要", category="Refund", priority="Medium",
            ))
        return SimpleNamespace(parsed=llm_service.SuggestedReply(suggested_reply="僅監看模式草稿"))

    def embed_spy(*args, **kwargs):
        config = kwargs["config"]
        if kwargs["model"] != EMBEDDING_MODEL or config.output_dimensionality != EMBEDDING_DIMENSION:
            raise BoundaryVerificationError("Unexpected embedding configuration")
        task_type = config.task_type
        if task_type not in (QUERY_TASK_TYPE, DOCUMENT_TASK_TYPE):
            raise BoundaryVerificationError("Unexpected embedding task type")
        contents = kwargs["contents"]
        for text in contents:
            result = verify_text(text, raw_values, require_placeholders=task_type == QUERY_TASK_TYPE)
            if task_type == QUERY_TASK_TYPE:
                evidence["Embedding"] = result
        if real_call:
            return original_embed(*args, **kwargs)
        return SimpleNamespace(embeddings=[
            SimpleNamespace(values=[1.0] + [0.0] * (EMBEDDING_DIMENSION - 1))
            for _ in contents
        ])

    engine = create_engine("sqlite://")
    try:
        SQLModel.metadata.create_all(engine)
        with (
            Session(engine) as session,
            patch.object(llm_service.client.models, "generate_content", new=generate_spy),
            patch.object(llm_service.client.models, "embed_content", new=embed_spy),
        ):
            ticket = Ticket(subject=subject, description=description, channel="web form")
            session.add(ticket)
            session.add(knowledge)
            session.commit()
            session.refresh(ticket)
            analyze_and_persist_ticket(session=session, ticket=ticket, analyze=llm_service.analyze_ticket)
            ranked = retrieve_ranked_knowledge(
                ticket=ticket, knowledge_entries=[knowledge],
                retrieval_service=SemanticRetrievalService(client=llm_service.client),
            )
            linked = link_and_verify_knowledge(
                session=session, ticket_id=ticket.id, knowledge_ids=[item.knowledge.id for item in ranked],
            )
            # Deliberately challenge reply-summary redaction, independently of model output.
            ticket.ai_summary = subject + "\n" + description
            session.add(ticket)
            session.commit()
            generate_and_persist_reply(
                session=session, ticket=ticket, knowledge_entries=linked,
                generate_reply=llm_service.generate_suggested_reply,
            )
            if ticket.status != "open" or ticket.subject != subject or ticket.description != description:
                raise BoundaryVerificationError("Original ticket state changed")
        if set(evidence) != {"AI Analysis", "Embedding", "Grounded Reply"}:
            raise BoundaryVerificationError("Incomplete boundary verification")
        return evidence
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-call", action="store_true", help="Run real SDK calls only after full dry-run preflight")
    args = parser.parse_args()
    print("PII Boundary Verification")
    try:
        if args.real_call:
            from dotenv import load_dotenv
            load_dotenv(BACKEND_DIR / ".env")
            if not os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
                raise BoundaryVerificationError("Real-call requires a configured key")
        evidence = run_verification()
        if args.real_call:
            evidence = run_verification(real_call=True)
        for stage, checks in evidence.items():
            print(f"\n{stage}:")
            for name, value in checks.items():
                print(f"- {name}: {str(value).lower()}")
            print("- PASS")
        print(f"\nMode: {'real-call' if args.real_call else 'dry-run (zero external requests)'}")
        print("Overall: PASS")
        return 0
    except Exception as error:
        # Do not print exception repr/traceback: upstream errors can echo inputs.
        print("Boundary verification: FAILED")
        cause = error
        while cause.__cause__ is not None:
            cause = cause.__cause__
        if isinstance(cause, BoundaryVerificationError) or not args.real_call:
            print("External AI call blocked.")
        else:
            print("Real provider call failed; verification stopped. No complete result reported.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
