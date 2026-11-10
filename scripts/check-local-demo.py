"""Read-only loopback readiness. No AI calls, database writes or secret output."""
import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import socket
import ssl
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def read_json(path, headers=None):
    with urlopen(Request("http://127.0.0.1:8000" + path, headers=headers or {}), timeout=8) as response:
        return json.load(response)


def tls_probe(host):
    with socket.create_connection((host, 443), timeout=8) as connection:
        with ssl.create_default_context().wrap_socket(connection, server_hostname=host):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", action="store_true", help="Privately prompt for local demo agent password")
    parser.add_argument("--network", action="store_true", help="DNS/TLS only; no model or authenticated API requests")
    args = parser.parse_args()
    checks = []

    def check(name, operation):
        try:
            passed = operation()
            checks.append({"check": name, "status": "pass" if passed is not False else "fail"})
        except Exception:
            # Never print raw exceptions: URLs or provider messages may contain secrets.
            checks.append({"check": name, "status": "fail"})

    check("document_backend", lambda: (lambda data: data.get("status") == "ok" and data.get("rag_mode") == "document")(read_json("/health")))

    def frontend():
        with urlopen("http://127.0.0.1:5173/support", timeout=8) as response:
            return response.status == 200
    check("support_frontend_http", frontend)
    headers = {}
    if args.agent:
        password = getpass.getpass("Local demo_agent password (not saved): ")
        headers["Authorization"] = "Basic " + base64.b64encode(("demo_agent:" + password).encode()).decode()
        password = None
    check("demo_email_and_quality_off", lambda: (lambda data: data.get("email_mode") == "demo" and data.get("quality_enabled") is False)(read_json("/demo/config", headers)))
    headers.clear()
    # File/parent environment is not the running child process's configuration.
    config = {**dotenv_values(ROOT / "backend/.env"), **os.environ}
    check("configured_gemini_key_present_not_runtime_verified", lambda: bool(config.get("GOOGLE_API_KEY") or config.get("GEMINI_API_KEY")))
    if args.network:
        check("gemini_dns_tls_only", lambda: tls_probe("generativelanguage.googleapis.com"))
        endpoint = config.get("AZURE_OPENAI_ENDPOINT", "") or ""
        if endpoint:
            parsed = urlsplit(endpoint)
            # Do not let arbitrary configuration turn this utility into a URL fetcher.
            if parsed.scheme == "https" and parsed.hostname and parsed.hostname.endswith(".openai.azure.com") and parsed.port in (None, 443):
                check("azure_dns_tls_only", lambda: tls_probe(parsed.hostname))
            else:
                checks.append({"check": "azure_dns_tls_only", "status": "not_checked_endpoint_not_allowlisted"})
    print(json.dumps({"checks": checks, "external_ai_calls": 0,
                      "limitations": "HTTP/TLS do not verify quota, deployment, model response, corpus or end-to-end generation. Startup separately verifies PostgreSQL corpus."}, indent=2))
    return 1 if any(item["status"] == "fail" for item in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
