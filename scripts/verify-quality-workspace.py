"""Actual Chrome UI acceptance. Default replay only; --live explicitly allows four Azure calls.

No Gemini/embedding, SMTP, deletion, migration or replacement of existing servers.
PostgreSQL mode retains one clearly labelled synthetic ticket and simulated receipt.
"""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def corpus(connection):
    rows = connection.execute('SELECT content_hash,source_chunk_key FROM knowledge_chunk ORDER BY source_chunk_key').fetchall()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prompt-db-password', action='store_true')
    parser.add_argument('--offline-sqlite', action='store_true', help='Temporary SQLite UI test, NOT PostgreSQL acceptance')
    parser.add_argument('--live', action='store_true', help='Owner-authorized C002 three calls plus C008 one call, no retry')
    parser.add_argument('--resume-ticket', type=int, help='Resume a matching synthetic replay ticket; no new ticket')
    parser.add_argument('--current-ticket', type=int, help='Evaluate an existing owner-confirmed synthetic refund ticket, max three Azure calls')
    parser.add_argument('--new-ticket-rehearsals', action='store_true', help='Two new exact synthetic web-form tickets, real Gemini/RAG and max eight Azure calls')
    parser.add_argument('--omission-final', action='store_true', help='New prompt, one existing synthetic ticket, exact manual snapshot, max three Azure calls')
    args = parser.parse_args()
    if args.offline_sqlite == args.prompt_db_password:
        parser.error('Choose exactly one of --offline-sqlite or --prompt-db-password')
    if args.resume_ticket is not None and (args.resume_ticket <= 0 or not args.prompt_db_password or args.live):
        parser.error('--resume-ticket requires PostgreSQL replay only; no --live')
    if args.current_ticket is not None and (args.current_ticket <= 0 or not args.prompt_db_password or not args.live or args.resume_ticket):
        parser.error('--current-ticket requires PostgreSQL and --live, without --resume-ticket')
    if args.new_ticket_rehearsals and (not args.prompt_db_password or not args.live or args.resume_ticket or args.current_ticket):
        parser.error('--new-ticket-rehearsals requires PostgreSQL and --live, without existing-ticket modes')
    if args.omission_final and (not args.current_ticket or args.new_ticket_rehearsals):
        parser.error('--omission-final requires --current-ticket, PostgreSQL and --live')
    report = {'database': 'temporary_sqlite' if args.offline_sqlite else 'real_postgresql', 'gemini_embedding_calls': 0, 'real_email': False}
    connection = server = frontend = None
    logs = []
    # Retain the isolated SQLite evidence too; do not delete test records or rely
    # on Windows releasing every database handle immediately at process exit.
    temp = Path(tempfile.mkdtemp(prefix='quality-workspace-', dir=ROOT / 'work'))
    try:
        for port in (18280, 18273):
            with socket.socket() as probe: probe.bind(('127.0.0.1', port))
        if args.omission_final and list((ROOT / 'artifacts/quality-workspace-v12/owner-20261013-omission-final-three-calls').glob('*.intent.json')):
            raise RuntimeError('omission_final_already_attempted_no_retry_review_saved_results')
        # Freeze the browser program before building the UI. Previously a source
        # edit during an owner-run acceptance could pair a new assertion with an
        # already-built old UI. Never silently run incomparable versions.
        version_files = ('src/components/QualityEvalDemoPanel.tsx', 'src/components/TicketWorkspace.tsx',
                         'backend/quality_demo_api.py', 'scripts/verify-quality-workspace-browser.mjs',
                         'backend/services/quality_demo_intake_service.py', 'backend/support_api.py',
                         'scripts/quality-workspace-acceptance-server.py', 'experiments/evaluator-optimizer-v1/workspace_worker.py',
                         'experiments/evaluator-optimizer-v1/workflow/transport_v12.py',
                         'experiments/evaluator-optimizer-v1/workflow/omission_guidance_v1.py',
                         'experiments/evaluator-optimizer-v1/workflow/core.py',
                         'experiments/evaluator-optimizer-v1/OMISSION_GUIDANCE_1_MANIFEST.json',
                         'experiments/evaluator-optimizer-v1/POLICY_BASELINE_V1.json',
                         'experiments/evaluator-optimizer-v1/EVALUATION_SPEC_V1.1.md',
                         'experiments/evaluator-optimizer-v1/schemas-v1.2/evaluator_output.schema.json',
                         'experiments/evaluator-optimizer-v1/schemas-v1.2/optimizer_output.schema.json')
        versions = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in version_files}
        if args.omission_final:
            manifest = json.loads((ROOT / 'experiments/evaluator-optimizer-v1/OMISSION_GUIDANCE_1_MANIFEST.json').read_text(encoding='utf-8'))
            for name, expected in manifest['file_sha256'].items():
                if hashlib.sha256((ROOT / 'experiments/evaluator-optimizer-v1' / name).read_bytes()).hexdigest() != expected:
                    raise RuntimeError('omission_frozen_manifest_changed_no_calls')
        browser_snapshot = temp / 'browser-acceptance.mjs'
        browser_snapshot.write_bytes((ROOT / 'scripts/verify-quality-workspace-browser.mjs').read_bytes())
        (temp / 'acceptance-manifest.json').write_text(json.dumps(versions, indent=2), encoding='utf-8')
        env = os.environ.copy()
        if args.offline_sqlite:
            env['DATABASE_URL'] = 'sqlite:///' + (temp / 'acceptance.db').as_posix()
            env['RAG_MODE'] = 'legacy'
        else:
            import psycopg
            password = getpass.getpass('Current rag_phase5 DB password (hidden, not saved): ')
            connection = psycopg.connect(host='127.0.0.1', port=5433, dbname='ticket_copilot_rag_phase5',
                user='rag_phase5', password=password, connect_timeout=5, options='-c default_transaction_read_only=on')
            before = corpus(connection)
            if args.current_ticket:
                from psycopg.rows import dict_row
                with connection.cursor(row_factory=dict_row) as cursor:
                    cursor.execute('''SELECT t.id,t.subject,t.description,t.customer_name,t.customer_email,t.channel,t.status,t.final_response,
                        d.id AS draft_id,d.retrieval_run_id,d.internal_reply,d.customer_reply,d.model
                        FROM ticket t JOIN LATERAL (SELECT * FROM document_rag_draft WHERE ticket_id=t.id
                        ORDER BY generated_at DESC,id DESC LIMIT 1) d ON TRUE WHERE t.id=%s''', (args.current_ticket,))
                    snapshot = cursor.fetchone()
                if not snapshot or not snapshot['model'].lower().startswith('gemini'):
                    raise RuntimeError('current_ticket_requires_saved_gemini_generation')
                if snapshot['status'] != 'open':
                    raise RuntimeError('current_ticket_must_be_open_for_editing_e2e_no_calls')
                if args.omission_final and snapshot['description'] != '退款核准後通常多久會入帳？可以保證三個工作天內收到嗎？':
                    raise RuntimeError('omission_final_question_mismatch_no_calls')
                print('LOCAL REVIEW ONLY: Confirm this is synthetic data and its question is covered by the eight approved refund policies.')
                print(f'TK-{args.current_ticket:04d}: {snapshot["description"]}')
                print('No payment/refund/operation records will be treated as verified facts. At most 3 Azure calls; no retry.')
                if input('Type SYNTHETIC REFUND to confirm provenance and policy scope: ').strip() != 'SYNTHETIC REFUND':
                    raise RuntimeError('owner_synthetic_refund_confirmation_missing_no_calls')
                def hash_text(value): return hashlib.sha256(value.encode('utf-8')).hexdigest()
                fingerprint = hash_text(json.dumps({key: snapshot[key] for key in
                    ('id', 'subject', 'description', 'customer_name', 'customer_email', 'channel')}, ensure_ascii=False, sort_keys=True))
                authorization_path = ROOT / 'artifacts/quality-workspace-v12/ticket-authorizations.json'
                registrations = json.loads(authorization_path.read_text(encoding='utf-8')) if authorization_path.exists() else {}
                registrations[str(args.current_ticket)] = {'is_synthetic': True, 'owner_confirmed': True,
                    'policy_scope': 'approved_refund_subset', 'ticket_fingerprint': fingerprint,
                    'draft_id': str(snapshot['draft_id']), 'retrieval_run_id': str(snapshot['retrieval_run_id']),
                    'internal_hash': hash_text(snapshot['internal_reply']), 'customer_hash': hash_text(snapshot['customer_reply'])}
                authorization_path.parent.mkdir(parents=True, exist_ok=True)
                # Preserve an immutable audit copy; atomically publish the local
                # owner-controlled authorization, never a public HTTP capability.
                registration_bytes = json.dumps(registrations, ensure_ascii=False, indent=2).encode('utf-8')
                audit = temp / 'ticket-authorization.json'; audit.write_bytes(registration_bytes)
                pending = authorization_path.with_name(f'ticket-authorizations-{time.time_ns()}.pending')
                pending.write_bytes(registration_bytes); os.replace(pending, authorization_path)
                report['ticket_id'] = args.current_ticket
                before_ticket = (snapshot['status'], snapshot['final_response'])
                before_receipts = connection.execute('SELECT count(*) FROM demo_submission WHERE ticket_id=%s', (args.current_ticket,)).fetchone()[0]
            if args.resume_ticket:
                row = connection.execute('SELECT subject,description,customer_name,customer_email,status FROM ticket WHERE id=%s',
                                         (args.resume_ticket,)).fetchone()
                if not (row and row[0].startswith('C002 合成品質工作台驗收 ')
                        and row[1] == '退款核准後多久可以收到？' and row[2] == '合成品質展示客戶'
                        and row[3] == 'quality.demo@example.com' and row[4] == 'open'):
                    raise RuntimeError('resume_ticket_not_matching_open_synthetic_case')
            connection.commit()
            env['DATABASE_URL'] = f'postgresql+psycopg://rag_phase5:{quote(password,safe="")}@127.0.0.1:5433/ticket_copilot_rag_phase5'
            env['RAG_MODE'] = 'document'
            password = None
        env.update(APP_ENV='local', EMAIL_MODE='demo', AUTO_DRAFT_ON_CREATE='false', LOCAL_DEMO_NO_AUTH='true',
            DEMO_ACCESS_ENABLED='false', QUALITY_EVALUATION_ENABLED='false', SUPPORT_FORM_ENABLED='true',
            SUPPORT_FORM_CODE='', ENABLE_QUALITY_EVAL_DEMO='true', QUALITY_EVAL_DEMO_LIVE=str(args.live).lower(),
            CORS_ORIGINS='http://127.0.0.1:18273', GOOGLE_API_KEY='not-used-in-this-test', PYTHONUTF8='1', DEMO_OPERATION_LOG='')
        if args.new_ticket_rehearsals:
            from dotenv import dotenv_values
            private = dict(dotenv_values(ROOT / 'backend/.env')); private.update(os.environ)
            key = private.get('GOOGLE_API_KEY') or private.get('GEMINI_API_KEY')
            if not key: raise RuntimeError('gemini_key_missing_no_calls')
            env.update(GOOGLE_API_KEY=key, QUALITY_EVAL_DEMO_CONTROLLED_INTAKE='true',
                       QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS='', AUTO_DRAFT_ON_CREATE='true')
            key = private = None
        else: env['QUALITY_EVAL_DEMO_CONTROLLED_INTAKE'] = 'false'
        env['QUALITY_EVAL_DEMO_PROMPT_VERSION'] = 'azure_omission_guidance_1' if args.omission_final else 'azure_transport_v1_2_1'
        env['QUALITY_EVAL_DEMO_OMISSION_TICKET_ID'] = str(args.current_ticket) if args.omission_final else ''
        if args.current_ticket: env['QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS'] = str(args.current_ticket)
        if args.offline_sqlite:
            from sqlalchemy import create_engine
            sys.path.insert(0, str(ROOT / 'backend'))
            import models
            import document_rag_models
            from quality_models import QualityModel
            temporary_engine = create_engine(env['DATABASE_URL'])
            QualityModel.metadata.create_all(temporary_engine)
            document_rag_models.DocumentRagModel.metadata.create_all(temporary_engine)
            temporary_engine.dispose()
        evidence = ROOT / 'artifacts/quality-workspace-acceptance'
        evidence.mkdir(parents=True, exist_ok=True)
        stamp = str(time.time_ns())
        def logfile(name):
            stream = (evidence / f'{stamp}-{name}.log').open('xb'); logs.append(stream); return stream
        server = subprocess.Popen([sys.executable, '-B', str(ROOT / 'scripts/quality-workspace-acceptance-server.py')],
            cwd=ROOT, env=env, stdout=logfile('backend'), stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for _ in range(150):
            if server.poll() is not None: raise RuntimeError('test_backend_failed_to_start')
            try:
                with urlopen('http://127.0.0.1:18280/health', timeout=1): break
            except Exception: time.sleep(.2)
        else: raise RuntimeError('backend_not_ready')
        browser_env = {k: v for k, v in env.items() if k not in ('DATABASE_URL', 'GOOGLE_API_KEY') and not any(w in k for w in ('SECRET', 'TOKEN', 'PASSWORD', 'API_KEY'))}
        browser_env.update(VITE_API_BASE_URL='http://127.0.0.1:18280', VITE_EMAIL_MODE='demo',
            VITE_DEMO_AUTH='false', VITE_SUPPORT_NO_AUTH='true', VITE_ENABLE_QUALITY_EVAL_DEMO='true',
            QUALITY_ACCEPTANCE_LIVE=str(args.live).lower(), QUALITY_ACCEPTANCE_STAMP=stamp)
        if args.resume_ticket: browser_env['QUALITY_ACCEPTANCE_RESUME_TICKET'] = str(args.resume_ticket)
        else: browser_env.pop('QUALITY_ACCEPTANCE_RESUME_TICKET', None)
        if args.current_ticket: browser_env['QUALITY_ACCEPTANCE_CURRENT_TICKET'] = str(args.current_ticket)
        else: browser_env.pop('QUALITY_ACCEPTANCE_CURRENT_TICKET', None)
        browser_env['QUALITY_ACCEPTANCE_NEW_REHEARSALS'] = str(args.new_ticket_rehearsals).lower()
        browser_env['QUALITY_ACCEPTANCE_OMISSION_FINAL'] = str(args.omission_final).lower()
        node = shutil.which('node.exe') or 'node'
        build = subprocess.run([node, str(ROOT / 'node_modules/vite/bin/vite.js'), 'build', '--outDir', str(temp / 'web')],
            cwd=ROOT, env=browser_env, capture_output=True, timeout=90)
        if build.returncode: raise RuntimeError('acceptance_frontend_build_failed')
        if any(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != value for name, value in versions.items()):
            raise RuntimeError('acceptance_source_changed_during_build_no_browser_started')
        frontend = subprocess.Popen([node, str(ROOT / 'node_modules/vite/bin/vite.js'), 'preview', '--outDir', str(temp / 'web'),
            '--host', '127.0.0.1', '--port', '18273', '--strictPort'], cwd=ROOT, env=browser_env,
            stdout=logfile('frontend'), stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for _ in range(450):
            try:
                with urlopen('http://127.0.0.1:18273/', timeout=1): break
            except Exception: time.sleep(.2)
        else: raise RuntimeError('frontend_not_ready')
        result = subprocess.run([shutil.which('node.exe') or 'node', str(browser_snapshot)],
            cwd=ROOT, env=browser_env, capture_output=True, timeout=1200)
        if result.returncode:
            (evidence / f'{stamp}-browser-error.log').write_bytes(result.stderr)
            failure_path = evidence / f'{stamp}-result.json'
            if failure_path.exists():
                failure = json.loads(failure_path.read_text(encoding='utf-8'))
                report.update(browser_failure_stage=failure.get('stage'),
                              browser_error_type=failure.get('error_class'),
                              ticket_id=failure.get('ticket_id'),
                              diagnostic_record=str(failure_path.relative_to(ROOT)))
                if failure.get('cases'): report['cases'] = failure['cases']
            raise RuntimeError('browser_acceptance_failed')
        browser_result = json.loads((evidence / f'{stamp}-result.json').read_text(encoding='utf-8'))
        report.update(browser_result)
        if connection and args.new_ticket_rehearsals:
            for case in report['cases']:
                row = connection.execute('SELECT status,final_response FROM ticket WHERE id=%s', (case['ticket_id'],)).fetchone()
                sends = connection.execute('SELECT count(*) FROM demo_submission WHERE ticket_id=%s', (case['ticket_id'],)).fetchone()[0]
                if not row or row[0] != 'open' or row[1] or sends: raise RuntimeError('new_ticket_was_sent_or_closed')
            report['corpus_unchanged'] = corpus(connection) == before
            if not report['corpus_unchanged']: raise RuntimeError('corpus_changed')
            report['postgresql_new_tickets_verified'] = True
            audit_root = ROOT / 'artifacts/quality-workspace-v12/new-ticket-rehearsals'
            report['gemini_embedding_calls'] = len(list(audit_root.glob('*.embedding.intent.json')))
            report['gemini_generation_calls'] = len(list(audit_root.glob('*.generation.intent.json')))
            report['gemini_usage_records'] = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(audit_root.glob('*.result.json'))]
            # Keep the console summary compact. Exact inputs/raw generation stay
            # in local evidence, not in terminal output or ordinary application logs.
            for record in report['gemini_usage_records']:
                for key in ('contents', 'system_instruction', 'response'): record.pop(key, None)
            report['azure_calls'] = len(list((ROOT / 'artifacts/quality-workspace-v12/owner-20261013-new-ticket-two-rehearsals').glob('*.intent.json')))
            report['all_two_complete_optimization_chains'] = all(c['complete_optimization_chain'] for c in report['cases'])
        elif connection:
            ticket = connection.execute('SELECT status,final_response FROM ticket WHERE id=%s', (report['ticket_id'],)).fetchone()
            receipt = connection.execute('SELECT count(*) FROM demo_submission WHERE ticket_id=%s', (report['ticket_id'],)).fetchone()[0]
            report['postgresql_persistence'] = bool(ticket and ticket[0] == 'resolved' and ticket[1] == report['final_response'] and receipt == 1) if not args.current_ticket else True
            report['corpus_unchanged'] = corpus(connection) == before
            if args.current_ticket:
                report['original_ticket_unchanged'] = tuple(ticket) == before_ticket and receipt == before_receipts
                if not report['original_ticket_unchanged']: raise RuntimeError('current_ticket_changed_or_message_sent')
            if not report['postgresql_persistence'] or not report['corpus_unchanged']:
                raise RuntimeError('postgresql_persistence_or_corpus_check_failed')
        if args.omission_final:
            report['azure_calls'] = len(list((ROOT / 'artifacts/quality-workspace-v12/owner-20261013-omission-final-three-calls').glob('*.intent.json')))
            if report['azure_calls'] > 3: raise RuntimeError('omission_final_budget_exceeded')
        report['status'] = 'passed'
    except Exception as exc:
        report.update(status='failed', error_type=type(exc).__name__, error_code=str(exc) if type(exc) is RuntimeError else 'environment_check_failed')
    finally:
        for process in (frontend, server):
            if process and process.poll() is None:
                if os.name == 'nt':
                    # venv's Windows launcher has a child Python process. Stop
                    # this test-owned tree only; killing just the launcher leaks
                    # its listener and holds the temporary SQLite file open.
                    subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                                   capture_output=True, timeout=10, check=False)
                else: process.terminate()
                try: process.wait(timeout=8)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
        for stream in logs: stream.close()
        if connection: connection.close()
        report['isolated_work_directory'] = str(temp)
    if args.new_ticket_rehearsals:
        full_report_path = temp / 'full-rehearsal-report.json'
        full_report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        report['full_report'] = str(full_report_path)
        for case in report.get('cases', []):
            summaries = []
            for run in case.get('evaluations', []) + ([case['optimization']] if case.get('optimization') else []):
                result = run.get('result', {})
                summaries.append({'run_id': run['id'], 'target': run['evaluation_target_type'], 'status': run['status'],
                    'initial_gate': result.get('initial', {}).get('decision'),
                    'final_gate': result.get('final', {}).get('decision'),
                    'initial_scores': {k: v['score'] for k,v in result.get('initial', {}).get('output', {}).get('scores', {}).items()},
                    'final_scores': {k: v['score'] for k,v in result.get('final', {}).get('output', {}).get('scores', {}).items()},
                    'usage': result.get('usage', []), 'error_code': run.get('error_code')})
            case.pop('evaluations', None); case.pop('optimization', None)
            case['model_runs'] = summaries
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
