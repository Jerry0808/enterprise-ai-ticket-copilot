"""Isolated TK-0042 experiment. Preparation is offline; execution needs fresh approval.

Never imports main/database, embeds, retrieves, writes tickets or sends mail.
Outputs are synthetic experiment artifacts, not production evaluation records.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DEFAULT_DIR = ROOT / "outputs/draft-attribution/tk0042-ab"
FILES = ("backend/services/document_reply_service.py", "backend/services/llm_service.py",
         "backend/services/document_ai_safety_service.py", "backend/services/pii_redaction_service.py",
         "backend/knowledge_corpus/novashop/canonical_documents.json",
         "scripts/draft-attribution-ab.py", "docs/draft-attribution/TK0042_AB_REVIEW.md")


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


def sdk_versions():
    return {name: importlib.metadata.version(name) for name in ("google-genai", "pydantic")}


def save_new(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


class RequestCaptured(Exception):
    pass


def capture(ticket, sources, model):
    # Reuse the production builder with a non-network client, not a copied prompt.
    with patch("dotenv.load_dotenv", return_value=False), patch.dict(os.environ,
            {"GOOGLE_API_KEY": "offline-placeholder", "LLM_MODEL": model}):
        from services import llm_service
        from services.document_reply_service import generate_document_reply
        captured = {}
        def generate_content(**kwargs):
            config = dict(kwargs["config"])
            config["response_schema"] = config["response_schema"].model_json_schema()
            captured.update(model=kwargs["model"], contents=kwargs["contents"], config=config)
            raise RequestCaptured()
        client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        with patch.object(llm_service, "LLM_MODEL", model):
            try:
                generate_document_reply(SimpleNamespace(**ticket),
                    [SimpleNamespace(**s) for s in sources], client=client)
            except RequestCaptured:
                pass
        if not captured:
            raise ValueError("request_not_captured")
        return captured


def validate_pair(bundle):
    if bundle["ticket_id"] != 42 or bundle["verified_facts"] != []:
        raise ValueError("unexpected_case")
    if [s["source_label"] for s in bundle["sources"]] != ["S1", "S2", "S3", "S4", "S5"]:
        raise ValueError("unexpected_sources")
    a, b = bundle["requests"]["A"], bundle["requests"]["B"]
    if a["model"] != b["model"] or a["config"] != b["config"]:
        raise ValueError("inconsistent_model_or_config")
    if a["contents"].split("<reference_data>")[0] != b["contents"].split("<reference_data>")[0]:
        raise ValueError("inconsistent_customer_input")
    for arm, sources in (("A", bundle["sources"]), ("B", bundle["sources"][3:])):
        if capture(bundle["ticket"], sources, a["model"]) != bundle["requests"][arm]:
            raise ValueError("request_reconstruction_mismatch")
        if len(json.dumps(bundle["requests"][arm], ensure_ascii=False)) > 60000:
            raise ValueError("request_too_large")


def prepare(directory):
    # A fixed target/query, one read-only repeatable-read snapshot; no credential output.
    sql = """BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
    SELECT json_build_object('kind','ticket','value',json_build_object(
      'id',id,'subject',subject,'description',description,'ai_summary',ai_summary)) FROM ticket WHERE id=42;
    SELECT json_build_object('kind','draft','value',row_to_json(d)) FROM document_rag_draft d
      WHERE ticket_id=42 ORDER BY generated_at DESC,id DESC LIMIT 1;
    SELECT json_build_object('kind','source','value',json_build_object(
      'chunk_id',c.id,'source_label',b.source_label,'rank',b.rank,'similarity',b.similarity,
      'document_title',d.title,'document_key',d.document_key,'version',d.version,
      'section',c.section_title,'page_start',c.page_start,'page_end',c.page_end,
      'source_type',d.document_type,'content',c.content,'content_hash',c.content_hash,
      'file_hash',d.file_hash,'rule_ids',c.provenance->'rule_ids'))
    FROM ticket_knowledge_chunk b JOIN knowledge_chunk c ON c.id=b.chunk_id
    JOIN knowledge_document d ON d.id=c.document_id WHERE b.retrieval_run_id=(
      SELECT retrieval_run_id FROM document_rag_draft WHERE ticket_id=42
      ORDER BY generated_at DESC,id DESC LIMIT 1) ORDER BY b.rank; COMMIT;"""
    completed = subprocess.run(["docker", "exec", "ticket-copilot-rag-phase5", "psql", "-U",
        "rag_phase5", "-d", "ticket_copilot_rag_phase5", "-X", "-At", "-c", sql],
        capture_output=True, encoding="utf-8", timeout=20)
    if completed.returncode:
        raise ValueError("readonly_snapshot_unavailable")
    rows = [json.loads(line) for line in completed.stdout.splitlines() if line.startswith("{")]
    tickets = [r["value"] for r in rows if r["kind"] == "ticket"]
    drafts = [r["value"] for r in rows if r["kind"] == "draft"]
    if len(tickets) != 1 or len(drafts) != 1:
        raise ValueError("missing_or_ambiguous_case")
    ticket, draft = tickets[0], drafts[0]
    if draft["id"] != "2a5f554d-ae89-4bd2-8349-52b9b187764d" or draft["retrieval_run_id"] != "17ad13aa-83ba-466a-b6b3-4751444a9e97":
        raise ValueError("historical_draft_changed")
    sources = [r["value"] for r in rows if r["kind"] == "source"]
    for source in sources:
        if sha256(source["content"].encode()).hexdigest() != source["content_hash"]:
            raise ValueError("source_hash_mismatch")
    bundle = dict(experiment="tk0042_ab_1", ticket_id=42, ticket=ticket, historical_draft=draft,
        verified_facts=[], sources=sources, requests={
            "A": capture(ticket, sources, draft["model"]),
            "B": capture(ticket, sources[3:], draft["model"])})
    validate_pair(bundle)
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("experiment_directory_not_empty")
    save_new(directory / "input.json", bundle)
    manifest = dict(experiment=bundle["experiment"], input_hash=digest(bundle), files=hashes(),
        sdk_versions=sdk_versions(), request_hashes={a:digest(r) for a,r in bundle["requests"].items()},
        sdk_options=dict(timeout_ms=60000, attempts=1), max_calls=2,
        approval="not_granted", parameters_note="temperature and output-token limit omitted, as in production; provider defaults not asserted")
    save_new(directory / "manifest.json", manifest)
    print(json.dumps(dict(status="prepared_no_model_calls", input_hash=manifest["input_hash"],
        request_hashes=manifest["request_hashes"], external_ai_calls=0)))


def load_checked(directory):
    bundle = json.loads((directory / "input.json").read_text(encoding="utf-8"))
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["input_hash"] != digest(bundle) or manifest["files"] != hashes() or manifest["sdk_versions"] != sdk_versions():
        raise ValueError("frozen_input_code_or_sdk_changed")
    validate_pair(bundle)
    if manifest["request_hashes"] != {a:digest(r) for a,r in bundle["requests"].items()}:
        raise ValueError("request_hash_mismatch")
    return bundle, manifest


def safe_diagnostic(error, stage):
    """Fixed categories only: never serialize exception text, args or locals."""
    from pydantic import ValidationError
    import httpx
    from google.genai.errors import APIError
    category = "unknown"
    if isinstance(error, ValidationError): category = "parameter_or_schema_validation"
    elif isinstance(error, APIError): category = "sdk_http_error"
    elif isinstance(error, (TimeoutError, httpx.TimeoutException)): category = "timeout"
    elif isinstance(error, httpx.TransportError): category = "transport_error"
    elif isinstance(error, (TypeError, ValueError)): category = "local_value_or_type_error"
    elif isinstance(error, OSError): category = "local_os_error"
    # Custom exception names can contain user input; allow only known modules.
    module = type(error).__module__
    name = type(error).__name__
    safe_class = name if (module == "builtins" or module.startswith(("httpx", "google.genai", "pydantic"))) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", name) else "unknown"
    code = getattr(error, "code", None)
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    location = None
    tb = error.__traceback__
    while tb:
        filename = Path(tb.tb_frame.f_code.co_filename)
        if filename.resolve() == Path(__file__).resolve():
            location = dict(file="scripts/draft-attribution-ab.py", function=tb.tb_frame.f_code.co_name, line=tb.tb_lineno)
        tb = tb.tb_next
    return dict(diagnostic_version="ab-safe-diagnostics-1", exception_class=safe_class,
        failure_stage=stage, error_category=category, sdk_error_code=code if type(code) is int else None,
        http_status=status if type(status) is int else (code if type(code) is int else None),
        sdk_versions=sdk_versions(), location=location)


def run_once(request, invoke, progress=None):
    from services.document_reply_service import InternalReply, validate_citations
    started = perf_counter()
    if progress is not None: progress["stage"] = "sdk_generate_content"
    response = invoke(request)
    if progress is not None: progress["stage"] = "response_validation"
    latency = (perf_counter() - started) * 1000
    usage = getattr(response, "usage_metadata", None)
    metadata = dict(actual_model=getattr(response, "model_version", None), llm_latency_ms=latency,
        usage={name:getattr(usage, field, None) for name,field in (
            ("input_tokens", "prompt_token_count"), ("output_tokens", "candidates_token_count"),
            ("total_tokens", "total_token_count"))})
    # Retain usage even for billable malformed/refused results.
    result = dict(metadata, status="contract_failed")
    feedback = getattr(response, "prompt_feedback", None)
    candidates = getattr(response, "candidates", None)
    if (feedback and getattr(feedback, "block_reason", None)) or not candidates or len(candidates) != 1:
        return dict(result, error_code="blocked_or_invalid_candidates")
    if str(getattr(candidates[0].finish_reason, "value", candidates[0].finish_reason)) != "STOP":
        return dict(result, error_code="incomplete_or_refused")
    if not isinstance(response.parsed, InternalReply):
        return dict(result, error_code="invalid_structured_output")
    raw = response.parsed.internal_reply.replace("\\r\\n", "\n").replace("\\n", "\n")
    result["internal_reply"] = raw
    labels = set(re.findall(r"\[(S\d+)\] Document:", request["contents"]))
    if set(re.findall(r"\[(S\d+)\]", raw)) - labels:
        return dict(result, error_code="unknown_citation_not_repaired")
    try:
        represented = validate_citations(raw, labels)
    except ValueError:
        return dict(result, error_code="invalid_citation_representation")
    return dict(result, status="generated_pending_human_review", customer_reply=represented.customer_reply)


def execute(directory, authorization_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", authorization_id or ""):
        raise ValueError("fresh_owner_authorization_required")
    bundle, manifest = load_checked(directory)
    # This CLI flag records approval supplied by the owner; it cannot infer consent.
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend/.env")
    if not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")):
        raise ValueError("missing_gemini_key")
    from google import genai
    from google.genai import types
    from services.document_reply_service import InternalReply
    # Exclusive durable claim for this exact experiment: no restart/retry/resume.
    save_new(directory / "execution-claim.json", dict(authorization_id=authorization_id,
        input_hash=manifest["input_hash"], max_calls=2, status="claimed_no_resume"))
    try:
        client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"),
            http_options=types.HttpOptions(timeout=60000, retry_options=types.HttpRetryOptions(attempts=1)))
    except Exception as error:
        save_new(directory / "initialization-result.json", dict(status="initialization_failed",
            diagnostic=safe_diagnostic(error, "client_initialization")))
        return
    actual_a = None
    try:
        for arm in ("A", "B"):
            request = bundle["requests"][arm]
            save_new(directory / f"{arm}-request.json", dict(request=request,
                sdk_options=manifest["sdk_options"], request_hash=digest(request)))
            save_new(directory / f"{arm}-call-claim.json", dict(arm=arm, sdk_attempts=1))
            started = perf_counter()
            progress = {"stage": "request_configuration"}
            try:
                config = dict(request["config"], response_schema=InternalReply)
                def invoke(req):
                    return client.models.generate_content(model=req["model"], contents=req["contents"], config=config)
                result = run_once(request, invoke, progress)
            except Exception as error:
                diagnostic = safe_diagnostic(error, progress["stage"])
                result = dict(status="api_or_local_failure", error_code="generation_failed_no_retry",
                    http_status=diagnostic["http_status"], elapsed_ms=(perf_counter()-started)*1000,
                    diagnostic=diagnostic)
            if arm == "A":
                actual_a = result.get("actual_model")
            elif actual_a != result.get("actual_model"):
                result.update(status="comparison_invalid", error_code="actual_model_mismatch")
            save_new(directory / f"{arm}-result.json", result)
            print(json.dumps(dict(arm=arm, status=result["status"], actual_model=result.get("actual_model"))))
            if result["status"] != "generated_pending_human_review":
                break
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("prepare", "check", "execute"))
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--authorization-id")
    args = parser.parse_args()
    try:
        if args.mode == "prepare": prepare(args.directory)
        elif args.mode == "check":
            load_checked(args.directory)
            print('{"status":"offline_preflight_passed","external_ai_calls":0}')
        else: execute(args.directory, args.authorization_id)
    except Exception:
        # Do not expose SDK exception bodies, SQL diagnostics or secrets.
        print('{"status":"stopped","detail":"Preflight or execution failed; do not retry paid execution."}')
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
