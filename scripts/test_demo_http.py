"""Windows PowerShell 5.1 JSON regression; synthetic loopback data only."""
import base64
import json
import os
from pathlib import Path
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

SUBJECT = '重複扣款那筆說退款了，但錢還沒回來'
TICKETS = [
    {'subject': '其他案件', 'ai_suggested_reply': '', 'document_context': None},
    {'subject': SUBJECT, 'ai_suggested_reply': '已保存測試草稿',
     'document_context': {'generation_id': 'synthetic-generation', 'sources': [{'id': 'synthetic-source'}]}},
]

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b'{broken' if self.path == '/bad' else
                json.dumps(TICKETS, ensure_ascii=False).encode('utf-8'))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass

class DemoHttpTests(unittest.TestCase):
    def test_utf8_case_selection_and_malformed_json_rejection(self):
        server = HTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = os.environ.copy()
        env['DEMO_COMMON_SCRIPT'] = str(Path(__file__).with_name('demo-common.ps1'))
        env['DEMO_HTTP_PROBE_URL'] = f'http://127.0.0.1:{server.server_port}'
        env['DEMO_HTTP_SUBJECT'] = base64.b64encode(SUBJECT.encode('utf-8')).decode('ascii')
        code = '''. $env:DEMO_COMMON_SCRIPT
$expected = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:DEMO_HTTP_SUBJECT))
$tickets = @(Invoke-DemoJson ($env:DEMO_HTTP_PROBE_URL + '/tickets'))
if ($tickets.Count -ne 2) { throw 'Ticket array was not enumerated correctly' }
$refund = @($tickets | Where-Object {
    $_.subject -eq $expected -and $_.ai_suggested_reply -and
    $_.document_context -and $_.document_context.generation_id -and @($_.document_context.sources).Count -gt 0
})
if ($refund.Count -ne 1) { throw 'Saved Chinese demo case selection failed' }
$rejected = $false
try { Invoke-DemoJson ($env:DEMO_HTTP_PROBE_URL + '/bad') | Out-Null } catch { $rejected = $true }
if (-not $rejected) { throw 'Malformed JSON was accepted' }
Write-Host 'PASS: UTF-8 JSON, ticket array enumeration, saved Chinese case selection, malformed JSON rejected.'
'''
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                     '-Command', code], env=env, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
            self.assertIn(b'PASS:', result.stdout)
            print(result.stdout.decode(errors='replace').strip())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

if __name__ == '__main__':
    unittest.main()
