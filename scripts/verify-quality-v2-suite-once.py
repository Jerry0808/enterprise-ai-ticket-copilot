"""Owner-authorized, standalone synthetic acceptance. No database or workflow.

Default is offline preparation only. --execute claims a permanent audit before
any SDK call; an existing audit forbids reruns, including interrupted runs.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
SUITE = ROOT / "docs/quality-acceptance/v2-cases.json"
AUDIT = ROOT / "artifacts/controlled-quality-v2-suite-20261009.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare_cases(*, rule_version=None):
    import services.quality_evaluation_service as provider
    suite = json.loads(SUITE.read_text(encoding="utf-8"))
    corpus_bytes = (ROOT / suite["canonical_path"]).read_bytes()
    if digest(corpus_bytes) != suite["canonical_sha256"]:
        raise ValueError("canonical_hash_mismatch")
    if (rule_version or suite["rule_version"]) != provider.RULE_VERSION or len(suite["cases"]) != 3:
        raise ValueError("suite_contract_mismatch")
    corpus = json.loads(corpus_bytes)
    prepared = []
    for case in suite["cases"]:
        sources = {}
        for label, ref in case["sources"].items():
            doc, = [d for d in corpus["documents"] if d["document_key"] == ref["document_key"]]
            section, = [s for s in doc["sections"] if s["section_key"] == ref["section_key"]]
            if any(p["authority_level"] != ref["authority"] for p in section["paragraphs"]):
                raise ValueError("authority_mismatch")
            sources[label] = (f"Document: {doc['title']}; Version: {corpus['corpus_version']}; "
                              f"Section: {section['title']}; Authority: {ref['authority']}\n"
                              + "\n".join(p["text"] for p in section["paragraphs"]))
        evidence = provider.prepare_evaluation_input(case["customer_issue"], case["draft"], sources)
        prepared.append((case, evidence))
    return suite, prepared


def main(*, rule_version=None, audit_path=AUDIT,
         authorization="owner_approved_three_synthetic_cases_once_each_20261009"):
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    import services.quality_evaluation_service as provider
    try:
        suite, prepared = prepare_cases(rule_version=rule_version)
    except Exception as error:
        print(json.dumps({"stage": "preflight_failed", "exception_class": type(error).__name__, "calls": 0}))
        return 1
    if not args.execute:
        print("Offline preflight PASS: 3 synthetic cases, canonical hash and safety preparation. External calls: 0.")
        return 0
    if audit_path.exists():
        print("STOP: authorization already claimed. Do not delete audit or rerun.")
        return 1
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend/.env")
    load_dotenv(ROOT / "scripts/.env.azure-test")
    try:
        endpoint, _, _ = provider._azure_settings()
        if urlsplit(endpoint).path.rstrip("/"):
            raise ValueError("resource_root_endpoint_required")
    except Exception as error:
        print(json.dumps({"stage": "configuration_failed", "exception_class": type(error).__name__, "calls": 0}))
        return 1
    state = {"authorization": authorization,
             "scope": "standalone_no_database_writes", "suite_id": suite["suite_id"],
             "suite_sha256": digest(SUITE.read_bytes()), "rule_version": provider.RULE_VERSION,
             "service_sha256": digest(Path(provider.__file__).read_bytes()),
             "canonical_sha256": suite["canonical_sha256"],
             "calls": {"azure_evaluation": 0, "query_embedding": 0, "draft_generation": 0},
             "stage": "claimed", "cases": [
                 {"id": c["id"], "status": "not_run", "sdk_calls": 0,
                  "input": asdict(e), "gold": c["gold"]} for c, e in prepared]}
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with audit_path.open("x", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
    except FileExistsError:
        print("STOP: authorization already claimed. External calls: 0.")
        return 1

    def save():
        audit_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    original = provider.AzureOpenAI
    active = None

    class AzureOnce:
        def __init__(self, *a, **kw):
            if kw.get("max_retries") != 0:
                raise RuntimeError("retry_policy_rejected")
            self.client = original(*a, **kw)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kw):
            if active["sdk_calls"] or state["calls"]["azure_evaluation"] >= 3:
                raise RuntimeError("call_limit_exceeded")
            # Persist the actual synthetic outbound request, never SDK settings,
            # headers, credentials or endpoint. Gold is NOT part of the request.
            active["request"] = {k: kw[k] for k in ("messages", "response_format", "temperature", "max_completion_tokens")}
            active["sdk_calls"] = 1
            active["status"] = "calling"
            state["calls"]["azure_evaluation"] += 1
            save()  # Fail closed before network if audit cannot be saved.
            return self.client.chat.completions.create(**kw)

        def close(self):
            self.client.close()

    def forbidden(*a, **kw):
        raise RuntimeError("Gemini_not_authorized")

    for index, (_, evidence) in enumerate(prepared):
        active = state["cases"][index]
        try:
            with patch.object(provider, "AzureOpenAI", AzureOnce), patch("google.genai.Client", forbidden):
                output = provider.evaluate(evidence)
            active["status"] = "contract_pass_semantic_review_pending"
            active["evaluation"] = asdict(output)
            active["evaluation"]["result"] = output.result.model_dump()
            active["summary"] = provider.summarize(output.result)
            active["status_matches_gold"] = {
                name: getattr(output.result, name).status in active["gold"][name]["allowed_statuses"]
                for name in provider.EvaluationResult.model_fields}
        except Exception as error:
            active["status"] = "failed_no_retry"
            active["exception_class"] = type(error).__name__
            active["error_type"] = error.reason if isinstance(error, provider.DraftGenerationError) else "acceptance_execution_failed"
            active["http_status"] = getattr(error, "http_status", None)
            if isinstance(error, provider.EvaluationValidationError):
                active["validation_dimension"] = error.dimension
                active["provider_metadata"] = error.provider_metadata
            state["stage"] = "stopped_on_first_failure"
            save()
            print(json.dumps({"stage": state["stage"], "case": active["id"], "error_type": active["error_type"], "calls": state["calls"]}))
            return 1
        save()
        print(json.dumps({"case": active["id"], "status": active["status"], "status_matches_gold": active["status_matches_gold"]}))
    state["stage"] = "completed_semantic_review_pending"
    save()
    print(json.dumps({"stage": state["stage"], "calls": state["calls"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
