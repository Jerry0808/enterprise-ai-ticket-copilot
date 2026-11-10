"""One isolated Azure generation using frozen B input; no DB/RAG/evaluator access."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
BASE = ROOT / "outputs/draft-attribution/tk0042-ab-2"
OUT = ROOT / "outputs/draft-attribution/tk0042-c-1"
EXPECTED_MODEL = "gpt-4.1-mini-2025-04-14"
SECRET_FILE = ROOT / "scripts/.env.azure-test"
FILES = ("scripts/draft-attribution-c.py", "backend/services/draft_generation_provider.py",
         "backend/services/document_reply_service.py", "docs/draft-attribution/TK0042_AB_REVIEW.md")

def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def hashes():
    return {f:sha256((ROOT/f).read_bytes()).hexdigest() for f in FILES}

def save(path, value):
    with path.open("x",encoding="utf-8") as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2)

def captured_request(system, user, deployment):
    from services import draft_generation_provider as provider
    sent = {}
    def create(**kwargs):
        sent.update(kwargs)
        return NS(model=EXPECTED_MODEL,usage=None,choices=[NS(finish_reason="stop",
            message=NS(refusal=None,content='{"internal_reply":"Offline capture only.[S4]"}'))])
    fake=NS(chat=NS(completions=NS(create=create)),close=lambda:None)
    with patch.dict(os.environ,{"AZURE_OPENAI_ENDPOINT":"https://offline.openai.azure.com/",
         "AZURE_OPENAI_API_KEY":"offline-placeholder","AZURE_OPENAI_DEPLOYMENT":deployment}), \
         patch.object(provider,"AzureOpenAI",return_value=fake):
        provider.generate_draft(provider_id="azure_gpt41_nano",system_prompt=system,user_prompt=user)
    return sent

def prepare():
    from dotenv import dotenv_values
    old=json.loads((BASE/"input.json").read_text(encoding="utf-8"))
    baseline=json.loads((BASE/"manifest.json").read_text(encoding="utf-8"))
    if digest(old)!=baseline["input_hash"]: raise ValueError("baseline_changed")
    b=old["requests"]["B"]
    if digest(b)!=baseline["request_hashes"]["B"]: raise ValueError("B_changed")
    settings=dotenv_values(SECRET_FILE)
    if not all(settings.get(k) for k in ("AZURE_OPENAI_ENDPOINT","AZURE_OPENAI_API_KEY","AZURE_OPENAI_DEPLOYMENT")):
        raise ValueError("missing_azure_settings")
    deployment=settings["AZURE_OPENAI_DEPLOYMENT"]
    bundle=dict(experiment="tk0042_c_1",ticket=old["ticket"],sources=old["sources"][3:],
        parent_B_hash=digest(b),request=captured_request(b["config"]["system_instruction"],b["contents"],deployment))
    if [s["source_label"] for s in bundle["sources"]]!=["S4","S5"]: raise ValueError("sources_changed")
    OUT.mkdir(exist_ok=False)
    save(OUT/"input.json",bundle)
    save(OUT/"manifest.json",dict(experiment=bundle["experiment"],input_hash=digest(bundle),
        request_hash=digest(bundle["request"]),files=hashes(),expected_model=EXPECTED_MODEL,
        deployment=deployment,api_version="2024-10-21",timeout_seconds=60,max_retries=0,max_calls=1,
        openai_sdk=importlib.metadata.version("openai"),pydantic=importlib.metadata.version("pydantic"),
        authorization="not_granted",credential_source="scripts/.env.azure-test",
        provider_branch="azure_gpt41_nano is legacy dispatch ID, not actual model identity"))

def check():
    b=json.loads((OUT/"input.json").read_text(encoding="utf-8"))
    m=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    original=json.loads((BASE/"input.json").read_text(encoding="utf-8"))
    from dotenv import dotenv_values
    settings=dotenv_values(SECRET_FILE)
    if m["files"]!=hashes() or m["input_hash"]!=digest(b) or m["request_hash"]!=digest(b["request"]):
        raise ValueError("freeze_changed")
    if m["openai_sdk"]!=importlib.metadata.version("openai") or m["pydantic"]!=importlib.metadata.version("pydantic"):
        raise ValueError("sdk_changed")
    if settings.get("AZURE_OPENAI_DEPLOYMENT")!=m["deployment"]: raise ValueError("deployment_changed")
    original_b=original["requests"]["B"]
    if b["parent_B_hash"]!=digest(original_b) or b["ticket"]!=original["ticket"] or b["sources"]!=original["sources"][3:]:
        raise ValueError("evidence_changed")
    if b["request"]!=captured_request(original_b["config"]["system_instruction"],original_b["contents"],m["deployment"]):
        raise ValueError("provider_request_changed")
    return b,m

def result_data(result):
    data=asdict(result)
    data["content"]=result.content.model_dump()
    return data

def validate_result(result, request):
    from services.document_reply_service import validate_citations
    data=result_data(result)
    if result.model_name!=EXPECTED_MODEL: raise ValueError("unexpected_actual_model")
    raw=result.content.internal_reply.replace("\\r\\n","\n").replace("\\n","\n")
    labels=set(re.findall(r"\[(S\d+)\]",raw))
    if labels-{"S4","S5"}: raise ValueError("unknown_citation")
    represented=validate_citations(raw,{"S4","S5"})
    data.update(internal_reply=raw,customer_reply=represented.customer_reply,cited_source_ids=sorted(labels),
        status="generated_pending_human_review")
    return data

def execute(authorization):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}",authorization or ""):
        raise ValueError("new_owner_approval_required")
    bundle,manifest=check()
    save(OUT/"execution-claim.json",dict(authorization_id=authorization,max_calls=1,no_resume=True))
    from dotenv import dotenv_values
    from services import draft_generation_provider as provider
    settings=dotenv_values(SECRET_FILE)
    result=None
    try:
        # Request-scoped subprocess environment; never mutate the running backend.
        with patch.dict(os.environ,{k:settings[k] for k in
             ("AZURE_OPENAI_ENDPOINT","AZURE_OPENAI_API_KEY","AZURE_OPENAI_DEPLOYMENT")}):
            result=provider.generate_draft(provider_id="azure_gpt41_nano",
                system_prompt=bundle["request"]["messages"][0]["content"],
                user_prompt=bundle["request"]["messages"][1]["content"])
        saved=validate_result(result,bundle["request"])
    except Exception as error:
        saved=dict(status="failed_no_retry",error_code="local_or_contract_error")
        if isinstance(error,provider.DraftGenerationError):
            saved.update(error_code=error.reason,http_status=error.http_status)
        elif isinstance(error,ValueError) and error.args in (("unexpected_actual_model",),("unknown_citation",)):
            saved["error_code"]=error.args[0]
        if result is not None:
            saved["provider_result"]=result_data(result)
        # No raw error strings, exception contexts, headers or credentials saved.
    save(OUT/"result.json",saved)
    print(json.dumps({"status":saved["status"]}))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("prepare","check","execute"))
    parser.add_argument("--authorization-id")
    args=parser.parse_args()
    if args.mode=="prepare": prepare()
    elif args.mode=="execute": execute(args.authorization_id)
    else: check()
