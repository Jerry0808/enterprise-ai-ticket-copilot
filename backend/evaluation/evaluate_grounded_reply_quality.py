"""Small manual generation review, not a retrieval benchmark or an LLM judge.

Default validates the five fixed contexts locally. --real-call generates at most
five drafts via the production redaction/generation/persistence path, using only
in-memory SQLite. No Analysis, Embedding, SMTP, Resolve or development DB access.
--case-id selects one existing quality context; the default remains all five.
The fixed three-article contexts include an adjacent article to challenge concise
selection. They are NOT claimed to be fresh semantic retrieval results.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-call", action="store_true")
    parser.add_argument("--case-id", help="Run or validate only this existing quality case.")
    args = parser.parse_args(argv)
    from dotenv import load_dotenv
    load_dotenv(BACKEND_DIR / ".env")
    from evaluation.evaluate_category_baseline import load_cases, validate_cases, build_knowledge_index
    cases = load_cases()
    validate_cases(cases)
    gold = {case["case_id"]: case for case in cases}
    knowledge = build_knowledge_index()
    contexts = json.loads(Path(__file__).with_name("grounded_reply_quality_cases.json").read_text(encoding="utf-8"))
    if len(contexts) != 5 or len({item["case_id"] for item in contexts}) != 5:
        raise ValueError("Expected five unique quality cases")
    if args.case_id is not None:
        available_ids = [context["case_id"] for context in contexts]
        if args.case_id not in available_ids:
            parser.error("Unknown --case-id. Available cases: " + ", ".join(available_ids))
        contexts = [context for context in contexts if context["case_id"] == args.case_id]
    for context in contexts:
        if context["case_id"] not in gold or len(set(context["knowledge_ids"])) != 3:
            raise ValueError("Invalid quality context")
        if not set(context["knowledge_ids"]).issubset(knowledge):
            raise ValueError("Unknown knowledge reference")
    print(f"Quality contexts: {len(contexts)} valid; fixed linked evidence, not retrieval evaluation.")
    if args.case_id is not None:
        print(f"Selected case: {args.case_id}")
    if not args.real_call:
        print("Mode: local validation; no external requests.")
        return 0

    from google import genai
    from google.genai import types
    from sqlmodel import Session, SQLModel, create_engine
    from models import Ticket
    from services import llm_service
    from services.pii_redaction_service import pii_redaction_service
    from services.ticket_ai_workflow_service import link_and_verify_knowledge, generate_and_persist_reply

    # Review budget is at most five physical requests; no automatic SDK retries.
    client = genai.Client(http_options=types.HttpOptions(
        retry_options=types.HttpRetryOptions(attempts=1)))
    engine = create_engine("sqlite://")
    requests = 0
    try:
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session, patch.object(llm_service, "client", client):
            print(f"Model: {llm_service.LLM_MODEL}; real generation only; temporary SQLite.")
            for context in contexts:
                case = gold[context["case_id"]]
                ticket = Ticket(subject=case["subject"], description=case["description"],
                                category=case["expected_category"], channel="web form")
                session.add(ticket)
                for kb_id in context["knowledge_ids"]:
                    # New objects keep canonical seed instances detached and untouched.
                    entry = knowledge[kb_id]
                    session.merge(type(entry)(id=entry.id, title=entry.title,
                                              category=entry.category, content=entry.content))
                session.commit()
                session.refresh(ticket)
                linked = link_and_verify_knowledge(session=session, ticket_id=ticket.id,
                                                   knowledge_ids=context["knowledge_ids"])
                requests += 1
                generate_and_persist_reply(session=session, ticket=ticket, knowledge_entries=linked,
                                           generate_reply=llm_service.generate_suggested_reply)
                if ticket.status != "open" or ticket.final_response:
                    raise RuntimeError("Draft-only invariant failed")
                # Redact output before printing; never print a mapping or provider exception.
                safe_draft = pii_redaction_service.redact_text(ticket.ai_suggested_reply).redacted_text
                print(f"\n{case['case_id']} | {case['expected_category']} | evidence: {', '.join(context['knowledge_ids'])}")
                print(safe_draft)
                print(f"Characters: {len(safe_draft)}; paragraphs: {len(safe_draft.split(chr(10) * 2))}; status: open")
        print(f"Completed: {len(contexts)}/{len(contexts)}; API requests: {requests}. Human rubric review required.")
        return 0
    except Exception as error:
        print(f"Real generation stopped; attempted requests: {requests}. No complete quality result claimed.")
        # Only an integer status code is safe to report; messages can echo inputs.
        code = getattr(error, "code", None)
        if isinstance(code, int):
            print(f"Provider status code: {code}")
        return 1
    finally:
        client.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
