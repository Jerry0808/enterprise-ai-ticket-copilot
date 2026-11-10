"""Test-owned local server; never starts generation or mail providers."""
import sys
import os
import json
import time
import hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

if __name__ == '__main__':
    if os.getenv('QUALITY_EVAL_DEMO_CONTROLLED_INTAKE', '').lower() == 'true':
        # Instrument the existing real SDK only. No fake output, altered prompt,
        # provider switch or silent retry; each exact fixture has one call/type.
        from google import genai
        from services.quality_demo_intake_service import STORE
        original_client = genai.Client
        def tracked(stage, call, single_attempt):
            def execute(*args, **kwargs):
                if not single_attempt: raise RuntimeError('controlled_generation_requires_no_sdk_retry')
                contents = str(kwargs.get('contents', ''))
                slots = [i for i in (1, 2) if f'合成退款新工單驗收 / {i}' in contents]
                if len(slots) != 1: raise RuntimeError('generation_outside_controlled_fixture')
                slot = slots[0]
                STORE.mkdir(parents=True, exist_ok=True)
                intent = STORE / f'{slot:02}.{stage}.intent.json'
                with intent.open('x', encoding='utf-8') as stream:
                    json.dump({'stage': stage, 'slot': slot, 'model': kwargs.get('model'),
                        'input_hash': hashlib.sha256(contents.encode()).hexdigest(), 'retry': False}, stream)
                    stream.flush(); os.fsync(stream.fileno())
                started = time.perf_counter()
                try:
                    response = call(*args, **kwargs)
                except Exception as exc:
                    (STORE / f'{slot:02}.{stage}.error.json').write_text(json.dumps({
                        'stage': stage, 'exception_class': type(exc).__name__, 'no_retry': True}), encoding='utf-8')
                    raise
                usage = getattr(response, 'usage_metadata', None)
                record = {'stage': stage, 'configured_model': kwargs.get('model'),
                    'actual_model': getattr(response, 'model_version', None),
                    'usage': usage.model_dump(mode='json') if usage else None,
                    'sdk_latency_ms': (time.perf_counter()-started)*1000,
                    'contents': contents,
                    'system_instruction': kwargs.get('config', {}).get('system_instruction') if isinstance(kwargs.get('config'), dict) else None}
                if stage == 'generation': record['response'] = response.model_dump(mode='json')
                with (STORE / f'{slot:02}.{stage}.result.json').open('x', encoding='utf-8') as stream:
                    json.dump(record, stream, ensure_ascii=False)
                return response
            return execute
        def audited_client(*args, **kwargs):
            options = kwargs.get('http_options')
            single_attempt = bool(options and options.retry_options and options.retry_options.attempts == 1)
            client = original_client(*args, **kwargs)
            client.models.embed_content = tracked('embedding', client.models.embed_content, single_attempt)
            client.models.generate_content = tracked('generation', client.models.generate_content, single_attempt)
            return client
        genai.Client = audited_client
    import uvicorn
    uvicorn.run('quality_demo_main:app', host='127.0.0.1', port=18280, log_level='error', access_log=False)
