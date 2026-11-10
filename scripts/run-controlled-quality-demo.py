"""Owner-authorized one-shot acceptance: at most one embedding/draft/evaluation.

Local DB password is read only in the terminal. Never imports the Azure smoke
script, never enables the server worker, never sends email. Audit blocks reruns.
"""
import getpass
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from types import SimpleNamespace
from urllib.request import Request, urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
AUDIT = ROOT / 'artifacts' / 'controlled-quality-20261008.json'


def read_api(path, payload=None):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    request = Request('http://127.0.0.1:8000' + path, data=data,
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode('utf-8'))


def main():
    if AUDIT.exists():
        print('STOP: this authorization already has an audit. Do not delete it or rerun.')
        return 1
    from dotenv import load_dotenv
    load_dotenv(ROOT / 'backend' / '.env')
    load_dotenv(ROOT / 'scripts' / '.env.azure-test')
    from sqlalchemy.engine import URL
    from sqlmodel import Session, create_engine, select
    from services.draft_generation_provider import _azure_settings
    try:
        _azure_settings()  # Validation only; no SDK request.
        if not (os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')):
            raise ValueError('missing_gemini_configuration')
        if read_api('/health').get('rag_mode') != 'document':
            raise ValueError('document_mode_required')
        config = read_api('/demo/config')
        if config.get('quality_enabled') or config.get('email_mode') != 'demo':
            raise ValueError('disable_background_evaluation_and_use_demo_email')
    except Exception:
        print('Preflight failed: verify model settings, document mode, demo email and disabled worker. External calls: 0.')
        return 1
    password = getpass.getpass('rag_phase5 DB password (hidden, not saved): ')
    engine = create_engine(URL.create('postgresql+psycopg', username='rag_phase5', password=password,
        host='127.0.0.1', port=5433, database='ticket_copilot_rag_phase5'), echo=False, hide_parameters=True)
    password = None
    try:
        from cloud_readiness import inspect_readiness
        if not inspect_readiness(engine)['ready']:
            raise ValueError('corpus_readiness_failed')
    except Exception:
        engine.dispose()
        print('DB/corpus preflight failed. External calls: 0. No ticket created.')
        return 1

    # Imports do not execute model requests. Local flags do not change the server.
    os.environ['APP_ENV'] = 'local'
    os.environ['QUALITY_EVALUATION_ENABLED'] = 'true'
    os.environ['EMAIL_MODE'] = 'demo'
    from google import genai
    import services.quality_evaluation_service as quality_provider
    from services.document_workflow_service import run_document_workflow
    from services.quality_task_service import process_one
    from document_rag_models import DocumentRagDraft
    from quality_models import QualityEvaluation

    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    state = {'authorization': '2026-10-08_max_one_each_no_retry', 'stage': 'starting',
             'calls': {'query_embedding': 0, 'draft_generation': 0, 'azure_evaluation': 0}}
    # Exclusive creation prevents two invocations from sharing this authorization.
    try:
        with AUDIT.open('x', encoding='utf-8') as stream:
            json.dump(state, stream)
    except FileExistsError:
        engine.dispose()
        print('STOP: authorization already claimed. External calls from this process: 0.')
        return 1

    def save():
        AUDIT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')

    def once(kind, call, *args, **kwargs):
        if state['calls'][kind] != 0:
            raise RuntimeError('call_limit_exceeded')
        state['calls'][kind] += 1
        state['stage'] = kind
        save()  # Persist attempt BEFORE SDK invocation, including unknown outcomes.
        started = perf_counter()
        try:
            response = call(*args, **kwargs)
        except Exception as error:
            state.setdefault('request_results', {})[kind] = {
                'status': 'failed', 'exception_class': type(error).__name__,
                'elapsed_ms': round((perf_counter() - started) * 1000, 2)}
            save()
            raise
        usage = getattr(response, 'usage_metadata', None)
        state.setdefault('request_results', {})[kind] = {
            'status': 'response_received', 'elapsed_ms': round((perf_counter() - started) * 1000, 2),
            'input_tokens': getattr(usage, 'prompt_token_count', None),
            'output_tokens': getattr(usage, 'candidates_token_count', None),
            'total_tokens': getattr(usage, 'total_token_count', None)}
        save()
        return response

    original_gemini = genai.Client
    original_azure = quality_provider.AzureOpenAI

    class GeminiProxy:
        def __init__(self, *args, **kwargs):
            options = kwargs.get('http_options')
            if options is None or options.retry_options.attempts != 1:
                raise RuntimeError('SDK_retry_policy_rejected')
            self.client = original_gemini(*args, **kwargs)
            self.models = SimpleNamespace(
                embed_content=lambda *a, **k: once('query_embedding', self.client.models.embed_content, *a, **k),
                generate_content=lambda *a, **k: once('draft_generation', self.client.models.generate_content, *a, **k))

        def __getattr__(self, name):
            return getattr(self.client, name)

    class AzureProxy:
        def __init__(self, *args, **kwargs):
            if kwargs.get('max_retries') != 0:
                raise RuntimeError('SDK_retry_policy_rejected')
            self.client = original_azure(*args, **kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(
                create=lambda *a, **k: once('azure_evaluation', self.client.chat.completions.create, *a, **k)))

        def close(self):
            self.client.close()

    success = False
    try:
        state['stage'] = 'create_ticket'
        save()
        ticket = read_api('/tickets', {
            'customer_name': '林先生', 'customer_email': 'demo.customer@example.com',
            'channel': 'web form', 'subject': '退款核准後仍未收到退款',
            'description': '您好，我的訂單已經收到退款核准通知，目前已經第 8 個工作天，但信用卡帳單上還沒有看到退款。請問大約還需要多久才能收到退款？'})
        state['ticket_id'] = ticket['id']
        save()
        print('Saved synthetic demo ticket: TK-' + str(ticket['id']).zfill(4))
        with patch('google.genai.Client', GeminiProxy), patch.object(quality_provider, 'AzureOpenAI', AzureProxy):
            workflow = run_document_workflow(engine=engine, ticket_id=ticket['id'])
            state['workflow'] = workflow.model_dump(mode='json')
            save()
            if workflow.retrieval.status != 'succeeded' or workflow.reply.status != 'succeeded':
                raise RuntimeError('workflow_failed_no_retry')
            with Session(engine) as session:
                draft = session.exec(select(DocumentRagDraft).where(DocumentRagDraft.ticket_id == ticket['id'])
                    .order_by(DocumentRagDraft.generated_at.desc())).one()
                task = session.exec(select(QualityEvaluation).where(QualityEvaluation.draft_id == draft.id)).one()
                state.update(draft_id=str(draft.id), retrieval_run_id=str(draft.retrieval_run_id), evaluation_id=str(task.id))
                task_id = task.id
            save()
            if not process_one(engine, evaluator=quality_provider.evaluate, evaluation_id=task_id):
                raise RuntimeError('target_task_not_processed')
            with Session(engine) as session:
                task = session.get(QualityEvaluation, task_id)
                state['evaluation'] = {'status': task.status, 'error_type': task.error_type,
                    'model': task.evaluator_model, 'input_tokens': task.input_tokens,
                    'output_tokens': task.output_tokens, 'total_tokens': task.total_tokens,
                    'llm_latency_ms': task.llm_latency_ms, 'score': task.score, 'major_risk': task.major_risk}
                success = task.status == 'completed'
        state['stage'] = 'completed' if success else 'evaluation_failed_no_retry'
    except Exception as error:
        state['stage'] = 'stopped_no_retry'
        state['exception_class'] = type(error).__name__  # Never raw exception text.
    finally:
        save()
        engine.dispose()
    print(json.dumps(state, ensure_ascii=False, indent=2))
    print('STOP. Do not rerun; keep the audit. No send/resolve was performed.')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
