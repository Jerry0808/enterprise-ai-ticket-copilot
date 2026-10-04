"""Isolated live Document RAG evaluation; no legacy retrieval or email actions."""
import argparse
import json
import os
from pathlib import Path
import sys
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlmodel import Session, create_engine, select
from document_rag_models import KnowledgeChunk, DocumentRagDraft
from document_rag_phase5 import prepare_schema
from models import Ticket
from services.document_retrieval_service import retrieve_document_chunks, persist_retrieval, sources_for_run
from services.document_reply_service import generate_and_save_document_draft
from services.document_reply_service import CitationValidationError
from verify_document_rag_postgres import checked_url, ENVIRONMENT_VARIABLE


CASES = Path(__file__).with_name("document_rag_v2_cases.json")
RESULTS = Path(__file__).with_name("document_rag_v2_actual_results.json")


def save_attempt(existing, case_id, record):
    """Retain prior evidence rather than erase successes with a later failure."""
    previous = existing.get(case_id)
    history = [] if previous is None else previous.get("previous_attempts", []) + [
        {key: value for key, value in previous.items() if key != "previous_attempts"}]
    existing[case_id] = {**record, "previous_attempts": history}
    RESULTS.write_text(json.dumps(existing, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def main():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-id", choices=[c["case_id"] for c in cases])
    parser.add_argument("--real-call", action="store_true")
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    selected = [c for c in cases if not args.case_id or c["case_id"] == args.case_id]
    if not args.real_call:
        print(json.dumps({"validated_cases": len(selected), "external_calls": 0}))
        return 0
    engine = create_engine(checked_url(os.environ.get(ENVIRONMENT_VARIABLE, "")), hide_parameters=True)
    existing = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    try:
        prepare_schema(engine)
        for case in selected:
            record = {"case_id": case["case_id"], "quality_review": "PENDING_HUMAN_RUBRIC"}
            try:
                with Session(engine) as session:
                    email = case["case_id"].lower() + "@example.com"
                    ticket = session.exec(select(Ticket).where(Ticket.customer_email == email,
                                         Ticket.subject == case["subject"])).first()
                    if not ticket:
                        ticket = Ticket(subject=case["subject"], description=case["description"],
                            customer_name="合成驗收客戶", customer_email=email, channel="web form")
                        session.add(ticket)
                        session.commit()
                        session.refresh(ticket)
                    ticket_id = ticket.id
                    session.expunge(ticket)
                batch = retrieve_document_chunks(engine=engine, ticket=ticket)
                results, fingerprint = batch.results, batch.corpus_fingerprint
                run_id = persist_retrieval(engine, ticket_id, results, fingerprint, batch.query_input_hash)
                with Session(engine) as session:
                    persisted = sources_for_run(session, run_id)
                    retrieved_sections = [session.get(KnowledgeChunk, UUID(r.chunk_id)).provenance["section_key"] for r in persisted]
                    required = {s["section_key"] for s in case["necessary_sources"]}
                    relevant_ranks = [i+1 for i, key in enumerate(retrieved_sections) if key in required]
                    record.update({"status": "retrieved", "retrieval_run_id": str(run_id), "corpus_fingerprint": fingerprint,
                        "sources": [{"source_label": r.source_label, "chunk_id": r.chunk_id, "document_id": r.document_id,
                            "title": r.document_title, "version": r.version, "section_key": retrieved_sections[i],
                            "pages": [r.page_start, r.page_end], "source_type": r.source_type, "similarity": r.similarity}
                            for i, r in enumerate(persisted)],
                        "excluded_from_positive_metrics": case["excluded_from_positive_retrieval_metrics"],
                        "section_recall_at_5": len(required.intersection(retrieved_sections))/len(required),
                        "reciprocal_rank_at_5": 1/min(relevant_ranks) if relevant_ranks else 0,
                        "relevant_document_hit_at_5": bool({s["document_key"] for s in case["necessary_sources"]}.intersection(
                            session.get(KnowledgeChunk, UUID(r.chunk_id)).provenance["document_key"] for r in persisted)),
                        "source_diversity": len({r.document_id for r in persisted})})
                if args.generate:
                    draft_id = generate_and_save_document_draft(engine=engine, ticket_id=ticket_id, run_id=run_id)
                    with Session(engine) as session:
                        draft = session.get(DocumentRagDraft, draft_id)
                        record.update({"status": "generated", "draft_id": str(draft_id),
                                       "internal_reply": draft.internal_reply, "customer_reply": draft.customer_reply,
                                       "citation_label_validation": "PASS"})
                save_attempt(existing, case["case_id"], record)
                print(json.dumps({"case_id": case["case_id"], "status": record["status"],
                                  "source_count": len(results)}))
            except Exception as exc:
                code = getattr(exc, "code", None)
                record.update({"status": "failed", "error_type": type(exc).__name__,
                    "http_status": code if isinstance(code, int) and 100 <= code <= 599 else None})
                if isinstance(exc, CitationValidationError):
                    record["validation_reason"] = str(exc)
                save_attempt(existing, case["case_id"], record)
                print(json.dumps(record))
                return 1
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
