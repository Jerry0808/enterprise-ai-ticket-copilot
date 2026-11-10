"""Real Chrome/session HTTP check against temporary SQLite; no production records or AI."""
import os
import argparse
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basic-challenge-control',action='store_true',help='Reproduce old HTTP Basic challenge in the isolated server only')
    parser.add_argument('--local-no-auth',action='store_true',help='Verify password-free local demo against temporary SQLite')
    args = parser.parse_args()
    for port in (18180,18173):
        with socket.socket() as probe: probe.bind(('127.0.0.1',port))
    with tempfile.TemporaryDirectory(prefix='copilot-session-') as directory:
        env = os.environ.copy()
        env.update(DATABASE_URL='sqlite:///' + str(Path(directory)/'session.db'),RAG_MODE='legacy',
            APP_ENV='local',EMAIL_MODE='demo',QUALITY_EVALUATION_ENABLED='false',DEMO_ACCESS_ENABLED='true',
            DEMO_ACCESS_USERNAME='demo_acceptance_agent',DEMO_ACCESS_PASSWORD=secrets.token_urlsafe(24),
            SUPPORT_FORM_ENABLED='false',GOOGLE_API_KEY='offline-never-used',DEMO_OPERATION_LOG='',
            CORS_ORIGINS='http://127.0.0.1:18173',LOCAL_ACCEPTANCE_BASIC_CONTROL=str(args.basic_challenge_control).lower())
        env['LOCAL_DEMO_NO_AUTH'] = str(args.local_no_auth).lower()
        if args.local_no_auth:
            env.update(DEMO_ACCESS_ENABLED='false', SUPPORT_FORM_ENABLED='true', SUPPORT_FORM_CODE='')
        code = '''
import main, database
import os
import runpy
from pathlib import Path
runpy.run_path(str(Path.cwd().parent/'scripts/local-acceptance-server.py'))
from quality_models import QualityModel
from document_rag_models import DocumentRagModel
main.seed_knowledge = lambda: None
database.create_db_and_tables()
QualityModel.metadata.create_all(database.engine)
DocumentRagModel.metadata.create_all(database.engine)
if os.getenv('LOCAL_ACCEPTANCE_BASIC_CONTROL') == 'true':
    @main.app.middleware('http')
    async def old_challenge(request, call_next):
        response = await call_next(request)
        if response.status_code == 401:
            response.headers['WWW-Authenticate'] = 'Basic realm="Copilot Demo"'
        return response
import uvicorn
uvicorn.run(main.app,host='127.0.0.1',port=18180,log_level='error',access_log=False)
'''
        server = subprocess.Popen([sys.executable,'-B','-c',code],cwd=ROOT/'backend',env=env,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if server.poll() is not None: raise RuntimeError('Isolated session server did not start')
                try:
                    with urlopen('http://127.0.0.1:18180/health',timeout=1): break
                except OSError: time.sleep(.2)
            else: raise RuntimeError('Isolated session server not ready')
            env.update(LOCAL_ACCEPTANCE_AGENT=env['DEMO_ACCESS_PASSWORD'],LOCAL_ACCEPTANCE_SUPPORT='unused-offline-code',
                LOCAL_ACCEPTANCE_SESSION_ONLY='true',LOCAL_ACCEPTANCE_VERIFY_EXISTING='false')
            for key in tuple(env):
                if key in {'DATABASE_URL','DEMO_ACCESS_PASSWORD'} or any(word in key for word in ('API_KEY','TOKEN','SECRET')):
                    del env[key]
            browser_script = 'scripts/verify-local-no-auth-browser.mjs' if args.local_no_auth else 'scripts/verify-dual-role-browser.mjs'
            result = subprocess.run([shutil.which('node.exe') or 'node',browser_script],cwd=ROOT,env=env)
        finally:
            if server.poll() is None:
                if os.name == 'nt':
                    subprocess.run(['taskkill.exe','/PID',str(server.pid),'/T','/F'],capture_output=True,check=False)
                else: server.terminate()
                server.wait(timeout=10)
        raise SystemExit(result.returncode)
