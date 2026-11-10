"""Authorized endpoint-correction acceptance, not a formal task retry.

Reads immutable evidence via local API. Writes only a separate local audit.
Never updates the exhausted task, its attempts, or management statistics.
"""
import importlib
import json
from pathlib import Path
import re
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))
AUDIT = ROOT / "artifacts" / "controlled-quality-20261008-endpoint-acceptance.json"
TASK = "12fbecf3-73a9-4307-bc13-028bdb402abe"
DRAFT = "44e3bbaa-260b-431a-8cb1-158636673d57"
RUN = "81a4f5de-a874-4e6b-99a8-2528246b2079"


def main(*, audit_path=AUDIT, authorization="owner_approved_one_azure_after_endpoint_correction"):
    if audit_path.exists():
        print("STOP: authorization already claimed. Do not delete audit or rerun.")
        return 1
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend" / ".env")
    load_dotenv(ROOT / "scripts" / ".env.azure-test")
    import services.quality_evaluation_service as provider
    read_api = importlib.import_module("run-controlled-quality-demo").read_api
    try:
        endpoint, _, _ = provider._azure_settings()
        if urlsplit(endpoint).path.rstrip("/"):
            raise ValueError("resource_root_endpoint_required")
        if read_api("/health").get("rag_mode") != "document":
            raise ValueError("document_mode_required")
        config = read_api("/demo/config")
        if config.get("quality_enabled") or config.get("email_mode") != "demo":
            raise ValueError("worker_must_be_off")
        detail = read_api("/quality/evaluations/" + TASK)
        task = detail["evaluation"]
        if not (task["id"] == TASK and task["ticket_id"] == 31
                and task["draft_id"] == DRAFT and task["retrieval_run_id"] == RUN
                and task["status"] == "failed" and task["attempts"] == 2
                and task["error_type"] == "rate_limited"):
            raise ValueError("ownership_or_original_attempt_mismatch")
        sources = detail["sources"]
        if len(sources) != 5 or {s["source_label"] for s in sources} != {"S1", "S2", "S3", "S4", "S5"}:
            raise ValueError("evidence_mismatch")
        evidence = provider.prepare_evaluation_input(
            f"{detail['subject']}\n{detail['customer_issue']}", detail["original_draft"],
            {s["source_label"]: f"Document: {s['document_title']}; Version: {s['version']}; "
             f"Section: {s['section']}; Pages: {s['page_start']}-{s['page_end']}; "
             f"Authority: {s['source_type']}\n{s['content']}" for s in sources})
    except Exception as error:
        print(json.dumps({"stage": "preflight_failed", "exception_class": type(error).__name__,
                          "external_calls": 0}))
        return 1

    state = {"authorization": authorization,
             "scope": "standalone_acceptance_not_persisted_quality_task",
             "ticket_id": 31, "draft_id": DRAFT, "retrieval_run_id": RUN, "evaluation_id": TASK,
             "original_task_status": task["status"], "original_task_attempts": task["attempts"],
             "calls": {"query_embedding": 0, "draft_generation": 0, "azure_evaluation": 0},
             "rule_version": provider.RULE_VERSION, "stage": "claimed"}
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with audit_path.open("x", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2)
    except FileExistsError:
        print("STOP: authorization already claimed. External calls: 0.")
        return 1

    def save():
        audit_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    original = provider.AzureOpenAI

    class AzureOnce:
        def __init__(self, *args, **kwargs):
            if kwargs.get("max_retries") != 0:
                raise RuntimeError("retry_policy_rejected")
            self.client = original(*args, **kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, *args, **kwargs):
            if state["calls"]["azure_evaluation"]:
                raise RuntimeError("call_limit_exceeded")
            state["calls"]["azure_evaluation"] = 1
            state["stage"] = "azure_evaluation"
            save()
            started = perf_counter()
            try:
                response = self.client.chat.completions.create(*args, **kwargs)
            except Exception as error:
                info = {"status": "failed", "exception_class": type(error).__name__,
                        "elapsed_ms": round((perf_counter() - started) * 1000, 2)}
                code = getattr(error, "status_code", None)
                if type(code) is int:
                    info["http_status"] = code
                body = getattr(error, "body", None)
                if isinstance(body, dict):
                    nested = body.get("error", body)
                    code = nested.get("code") if isinstance(nested, dict) else None
                    if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code):
                        info["provider_error_code"] = code
                state["request"] = info  # No raw message, headers, keys, URL or payload.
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
        with patch.object(provider, "AzureOpenAI", AzureOnce), patch("google.genai.Client", forbidden):
            output = provider.evaluate(evidence)
        state["evaluation"] = {"model": output.model, "deployment": output.deployment,
            "input_tokens": output.input_tokens, "output_tokens": output.output_tokens,
            "total_tokens": output.total_tokens, "llm_latency_ms": output.latency_ms,
            "result": output.result.model_dump(), "summary": provider.summarize(output.result)}
        state["stage"] = "completed"
        success = True
    except Exception as error:
        state["stage"] = "failed_no_retry"
        state["error_type"] = getattr(error, "reason", "evaluation_failed")
        state["exception_class"] = type(error).__name__
        if isinstance(error, provider.EvaluationValidationError):
            state["validation_dimension"] = error.dimension
    finally:
        save()
    print(json.dumps(state, ensure_ascii=False, indent=2))
    print("STOP. Formal task unchanged. No retrieval, new draft, send or resolve.")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
