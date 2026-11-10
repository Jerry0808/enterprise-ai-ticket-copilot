"""One explicitly authorized Azure-only retry of TK-0031; audit prevents reruns."""
import getpass
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
AUDIT = ROOT / "artifacts" / "controlled-quality-20261008-azure-retry1.json"
TASK_ID = UUID("12fbecf3-73a9-4307-bc13-028bdb402abe")
DRAFT_ID = UUID("44e3bbaa-260b-431a-8cb1-158636673d57")
RUN_ID = UUID("81a4f5de-a874-4e6b-99a8-2528246b2079")


def main():
    if AUDIT.exists():
        print("STOP: this authorization already has an audit. Do not rerun or delete it.")
        return 1
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend" / ".env")
    load_dotenv(ROOT / "scripts" / ".env.azure-test")
    from importlib import import_module
    read_api = import_module("run-controlled-quality-demo").read_api
    from sqlalchemy.engine import URL
    from sqlmodel import Session, create_engine
    from document_rag_models import DocumentRagDraft, DocumentRetrievalRun
    from quality_models import QualityEvaluation
    import services.quality_evaluation_service as provider
    from services.quality_task_service import process_one, retry_failed
    from services.document_retrieval_service import sources_for_run
    try:
        provider._azure_settings()  # Configuration validation, not an API call.
        if read_api("/health").get("rag_mode") != "document":
            raise ValueError()
        config = read_api("/demo/config")
        if config.get("quality_enabled") or config.get("email_mode") != "demo":
            raise ValueError()
    except Exception:
        print("STOP: require Document mode, demo email, Azure settings and disabled background worker. Calls: 0.")
        return 1
    password = getpass.getpass("rag_phase5 DB password (hidden, not saved): ")
    engine = create_engine(URL.create("postgresql+psycopg", username="rag_phase5", password=password,
        host="127.0.0.1", port=5433, database="ticket_copilot_rag_phase5"),
        echo=False, hide_parameters=True)
    password = None
    try:
        with Session(engine) as session:
            task = session.get(QualityEvaluation, TASK_ID)
            draft = session.get(DocumentRagDraft, DRAFT_ID)
            run = session.get(DocumentRetrievalRun, RUN_ID)
            if not task or not draft or not run or not (
                task.ticket_id == draft.ticket_id == run.ticket_id == 31
                and task.draft_id == draft.id == DRAFT_ID
                and task.retrieval_run_id == draft.retrieval_run_id == run.id == RUN_ID
                and task.status == "failed" and task.error_type == "rate_limited" and task.attempts == 1
            ):
                raise ValueError()
            sources = sources_for_run(session, RUN_ID)
            if len(sources) != 5:
                raise ValueError()
            before = {"status": task.status, "error_type": task.error_type, "attempts": task.attempts,
                      "started_at": str(task.started_at), "finished_at": str(task.finished_at)}
    except Exception:
        engine.dispose()
        print("STOP: DB, original failed attempt or exact draft/source ownership check failed. Calls: 0.")
        return 1
    state = {"authorization": "owner_approved_one_azure_evaluation_after_10000_tpm",
        "ticket_id": 31, "draft_id": str(DRAFT_ID), "retrieval_run_id": str(RUN_ID),
        "evaluation_id": str(TASK_ID), "previous_attempt": before,
        "calls": {"query_embedding": 0, "draft_generation": 0, "azure_evaluation": 0},
        "stage": "claimed"}
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    try:
        with AUDIT.open("x", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2)
    except FileExistsError:
        engine.dispose()
        print("STOP: authorization already claimed. Calls: 0.")
        return 1

    def save():
        AUDIT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    original = provider.AzureOpenAI

    class AzureOnce:
        def __init__(self, *args, **kwargs):
            if kwargs.get("max_retries") != 0:
                raise RuntimeError("SDK_retry_policy_rejected")
            self.client = original(*args, **kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, *args, **kwargs):
            if state["calls"]["azure_evaluation"] != 0:
                raise RuntimeError("call_limit_exceeded")
            state["calls"]["azure_evaluation"] = 1
            state["stage"] = "azure_evaluation"
            save()  # Claim the paid attempt before sending, including unknown outcomes.
            started = perf_counter()
            try:
                response = self.client.chat.completions.create(*args, **kwargs)
            except Exception as error:
                state["request"] = {"status": "failed", "exception_class": type(error).__name__,
                    "http_status": getattr(error, "status_code", None),
                    "elapsed_ms": round((perf_counter() - started) * 1000, 2)}
                save()
                raise
            usage = response.usage
            state["request"] = {"status": "response_received", "model": response.model,
                "elapsed_ms": round((perf_counter() - started) * 1000, 2),
                "input_tokens": getattr(usage, "prompt_tokens", None),
                "output_tokens": getattr(usage, "completion_tokens", None),
                "total_tokens": getattr(usage, "total_tokens", None)}
            save()
            return response

        def close(self):
            self.client.close()

    def forbidden(*args, **kwargs):
        raise RuntimeError("Gemini_not_authorized")

    success = False
    try:
        # Only this process changes flags. The application's background worker stays off.
        with patch.dict(os.environ, {"APP_ENV": "local", "EMAIL_MODE": "demo"}), \
             patch.object(provider, "AzureOpenAI", AzureOnce), patch("google.genai.Client", forbidden):
            with Session(engine) as session:
                if not retry_failed(session, TASK_ID):
                    raise RuntimeError("retry_not_available")
                session.commit()
            if not process_one(engine, evaluator=provider.evaluate, evaluation_id=TASK_ID):
                raise RuntimeError("target_task_not_processed")
            with Session(engine) as session:
                task = session.get(QualityEvaluation, TASK_ID)
                state["evaluation"] = {name: getattr(task, name) for name in (
                    "status", "attempts", "error_type", "evaluator_model", "deployment_name", "score",
                    "major_risk", "input_tokens", "output_tokens", "total_tokens", "llm_latency_ms", "result")}
                success = task.status == "completed"
            state["stage"] = "completed" if success else "failed_no_retry"
    except Exception as error:
        state["stage"] = "stopped_no_retry"
        state["exception_class"] = type(error).__name__
    finally:
        save()
        engine.dispose()
    print(json.dumps(state, ensure_ascii=False, indent=2))
    print("STOP. No more retries. No retrieval, draft generation, send or resolve performed.")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
