"""Owner-scoped local acceptance: real public app records retained, never deleted.

Creates exactly three synthetic manual-path cases on success. Does not run AI.
Uses the existing local Docker DB credential only in memory; never prints it.
"""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.parse import quote
from urllib.request import urlopen

import psycopg

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / 'artifacts/dual-role'


def corpus(connection):
    digest = hashlib.sha256()
    counts = []
    for table in ('knowledge_document','knowledge_chunk'):
        # Fixed identifiers, no user text in SQL.
        rows = connection.execute(f'SELECT row_to_json(t)::text FROM public.{table} t ORDER BY row_to_json(t)::text').fetchall()
        counts.append(len(rows))
        for row, in rows: digest.update(row.encode())
    embeddings = connection.execute('SELECT count(*) FROM knowledge_chunk WHERE embedding IS NOT NULL').fetchone()[0]
    if (*counts, embeddings) != (7,12,12): raise RuntimeError('corpus_not_ready')
    connection.commit()
    return digest.hexdigest()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--create-synthetic-records',action='store_true',
                        help='Required acknowledgement: this writes three synthetic tickets and demo receipts, retains all records')
    mode.add_argument('--verify-existing',action='store_true',help='Verify the previous three tickets and session logout; creates no tickets or send receipts')
    parser.add_argument('--prompt-db-password',action='store_true',help='Enter the current DB password privately in the terminal')
    args = parser.parse_args()
    server = None
    report = {'mode':'real_postgresql_manual_path_no_ai','external_ai_calls':0,'schema_migrations':0}
    try:
        for port in (18180,18173):
            with socket.socket() as probe: probe.bind(('127.0.0.1',port))
        docker = shutil.which('docker.exe') or str(Path(os.environ['ProgramFiles']) / 'Docker/Docker/resources/bin/docker.exe')
        result = subprocess.run([docker,'inspect','ticket-copilot-rag-phase5'],capture_output=True,check=True)
        config = json.loads(result.stdout)[0]
        if not config['State']['Running']: raise RuntimeError('container_not_running')
        values = dict(item.split('=',1) for item in config['Config']['Env'] if '=' in item)
        if values.get('POSTGRES_USER') != 'rag_phase5' or values.get('POSTGRES_DB') != 'ticket_copilot_rag_phase5':
            raise RuntimeError('unexpected_database')
        password = getpass.getpass('Current rag_phase5 DB password (hidden, not saved): ') if args.prompt_db_password else values['POSTGRES_PASSWORD']
        values.clear(); config = result = None
        with psycopg.connect(host='127.0.0.1',port=5433,dbname='ticket_copilot_rag_phase5',user='rag_phase5',password=password,
                             connect_timeout=8,options='-c default_transaction_read_only=on') as connection:
            before = corpus(connection)
            env = os.environ.copy()
            env.update(DATABASE_URL=f'postgresql+psycopg://rag_phase5:{quote(password,safe="")}@127.0.0.1:5433/ticket_copilot_rag_phase5',
                RAG_MODE='document',AUTO_DRAFT_ON_CREATE='false',PGOPTIONS='-c default_transaction_read_only=off',APP_ENV='local',EMAIL_MODE='demo',
                QUALITY_EVALUATION_ENABLED='false',DEMO_ACCESS_ENABLED='true',DEMO_ACCESS_USERNAME='demo_acceptance_agent',
                DEMO_ACCESS_PASSWORD=secrets.token_urlsafe(24),SUPPORT_FORM_ENABLED='true',SUPPORT_FORM_CODE=secrets.token_urlsafe(24),
                GOOGLE_API_KEY='offline-acceptance-never-used',DEMO_OPERATION_LOG='',CORS_ORIGINS='http://127.0.0.1:18173')
            password = None
            server = subprocess.Popen([sys.executable,'-B',str(ROOT/'scripts/local-acceptance-server.py')],cwd=ROOT/'backend',env=env,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            deadline = time.monotonic()+30
            while True:
                if server.poll() is not None: raise RuntimeError('acceptance_backend_failed_to_start')
                try:
                    with urlopen('http://127.0.0.1:18180/health',timeout=1) as response:
                        if json.load(response).get('rag_mode') == 'document': break
                except Exception:
                    if time.monotonic() > deadline: raise RuntimeError('acceptance_backend_not_ready') from None
                    time.sleep(.2)
            env.update(LOCAL_ACCEPTANCE_AGENT=env['DEMO_ACCESS_PASSWORD'],LOCAL_ACCEPTANCE_SUPPORT=env['SUPPORT_FORM_CODE'],
                       LOCAL_ACCEPTANCE_RUN=str(int(time.time())),LOCAL_ACCEPTANCE_VERIFY_EXISTING=str(args.verify_existing).lower())
            # Do not expose database or model credentials to the browser process.
            for name in tuple(env):
                if name in {'DATABASE_URL','DEMO_ACCESS_PASSWORD','SUPPORT_FORM_CODE'} or any(word in name for word in ('API_KEY','TOKEN','SECRET')):
                    del env[name]
            browser = subprocess.run([shutil.which('node.exe') or 'node','scripts/verify-dual-role-browser.mjs'],cwd=ROOT,env=env,
                                     capture_output=True,timeout=180)
            env.clear()
            results = json.loads((RESULT/'browser-result.json').read_text(encoding='utf-8'))
            report.update(browser_status=results.get('status'),browser_failure_stage=results.get('failure_stage'),
                          logout_http_status=results.get('logout_http_status'))
            if len(results['cases']) != 3: raise RuntimeError('incomplete_browser_cases')
            for case in results['cases']:
                row = connection.execute('SELECT subject,channel,status,final_response,used_ai_suggestion FROM ticket WHERE id=%s',(case['ticket_id'],)).fetchone()
                if not row or tuple(row[:4]) != (case['subject'],'web form','resolved',case['final_response']) or row[4]:
                    raise RuntimeError('persisted_ticket_mismatch')
                if connection.execute('SELECT count(*) FROM demo_submission WHERE ticket_id=%s',(case['ticket_id'],)).fetchone()[0] != 1:
                    raise RuntimeError('demo_receipt_count_mismatch')
                for table in ('document_retrieval_run','document_rag_draft','email_outbound_delivery'):
                    if connection.execute(f'SELECT count(*) FROM {table} WHERE ticket_id=%s',(case['ticket_id'],)).fetchone()[0]:
                        raise RuntimeError('unexpected_ai_or_email_record')
                connection.commit()
            if corpus(connection) != before: raise RuntimeError('corpus_fingerprint_changed')
            report.update(status='passed',ticket_ids=[case['ticket_id'] for case in results['cases']],
                          corpus_unchanged=True,postgresql_direct_sql='passed',manual_path='passed',ai_rag='not_executed')
            if browser.returncode or results.get('status') != 'passed': raise RuntimeError('browser_acceptance_failed')
    except Exception as error:
        # Fixed error categories only. No raw SQL, URLs, provider errors or secrets.
        safe = {'corpus_not_ready','container_not_running','unexpected_database','acceptance_backend_failed_to_start',
                'acceptance_backend_not_ready','browser_acceptance_failed','incomplete_browser_cases','persisted_ticket_mismatch',
                'demo_receipt_count_mismatch','unexpected_ai_or_email_record','corpus_fingerprint_changed'}
        report.update(status='failed',error_type=str(error) if str(error) in safe else type(error).__name__)
    finally:
        if server and server.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill.exe','/PID',str(server.pid),'/T','/F'],capture_output=True,check=False)
            else:
                server.terminate()
            try: server.wait(timeout=8)
            except subprocess.TimeoutExpired: server.kill(); server.wait(timeout=8)
        RESULT.mkdir(parents=True,exist_ok=True)
        (RESULT/'postgresql-result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        (RESULT/f'postgresql-result-{time.time_ns()}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(run())
