# TK-0042 technical diagnosis — ab-safe-diagnostics-1

## Findings and limits

The first A record is preserved: api_or_local_failure, generation_failed_no_retry,
34.0859 ms, no HTTP status, model identity or usage. The exception was discarded by
execute's broad exception handler. It cannot be recovered from that JSON.
The failed region includes request configuration, SDK invocation and response
validation. Exact failure stage and original cause remain **unknown**. Short latency
does not prove the request never left the machine or that it was not billable.

## Production versus isolated path

| Concern | Production Document service | Isolated experiment | Finding |
|---|---|---|---|
| Prompt and contents | generate_document_reply | Captured from that service | Same request builder |
| Key loading | llm_service load_dotenv(), SDK env discovery | Explicit backend/.env; existing process env wins; GOOGLE_API_KEY then GEMINI_API_KEY | Potential deployment-context difference, not established failure |
| Working directory | Backend startup context | Root script adds backend to sys.path; explicit dotenv path | Imports resolve; no demonstrated error |
| Client | New genai.Client for document generation | Explicit key, new genai.Client | Both sync, timeout 60000, attempts 1 |
| Model | llm_service LLM_MODEL | Frozen request model | No model change; server acceptance untested |
| Structured output | InternalReply class | Same class replaces serialized schema at call | Offline SDK accepts both |
| Response handling | Parsed InternalReply + citation handling | Additional candidate/finish/unknown-label checks | Can fail after response; old catch lost this distinction |

Do not confuse llm_service's legacy global client (attempts=3) with the Document
service's fresh client (attempts=1). The experiment does not use the global client
for paid generation. capture() temporarily substitutes an offline key, restores
environment afterwards, and uses an injected non-network client. The paid path
constructs a separate client using the explicit backend credentials.

Current read-only environment inspection found backend/.env present, root .env
absent, GEMINI_API_KEY configured in backend/.env, and neither Gemini key in the
parent process environment. No inspected Vertex, alternate-base-URL or proxy
override was present. Values were not printed or stored. This is not a credential,
quota or network validation and cannot reconstruct the old process environment.

## Offline checks

Real google-genai 2.24.0, with HTTP send replaced before invocation, accepted both
frozen A and B requests and parsed a synthetic structured response. Production A
and isolated A generated identical SDK HTTP JSON bodies under the same model and
injected client. No real HTTP request was sent.

An intentionally invalid parameter is reproducibly rejected before fake transport;
the frozen parameters did **not** reproduce that error. Fake SDK tests cover client
initialization failure, SDK timeout, response-property parsing failure and success.
These checks rule out the tested deterministic parameter/build incompatibility;
they do not establish successful credentials, network access or model availability.

## Minimal diagnostic changes

Only scripts/draft-attribution-ab.py and its offline tests are modified. Error
records now include diagnostic version, allowlisted exception class, stage,
numeric SDK/HTTP status where available, SDK versions, safe category, and local
script function/line. Unknown errors remain unknown. Exception messages, args,
traceback locals, headers, credentials and response bodies are never serialized.

Stages: client_initialization, request_configuration, sdk_generate_content,
response_validation. SDK generation includes its own request-build, transport and
parse steps: that stage alone does not prove a request was transmitted.

The exclusive execution claim is now established before client initialization;
initialization errors get a separate safe result and cannot enable resume.
The old A-result, claims, input and manifest are untouched. The changed script
intentionally no longer matches the old manifest; never update that historical
manifest or delete its execution lock to rerun it.

## Decision

No confirmed production defect or specific original SDK/network root cause was
found within this offline scope. The confirmed tool defect is loss of exception
diagnostics. No RAG/Prompt/model/Gold change is justified by this failure.

Before requesting paid A/B again, freeze a **new** experiment ID and revision in a
separate directory, retaining old artifacts and the unchanged request hashes.
Perform its offline preflight first. Any future model call needs new explicit
approval. Prefer an environment already used successfully by the local backend;
do not silently retry this failed execution. No paid authorization is requested
or exercised by this diagnostic phase.

## Validation actually performed in this diagnostic phase

- Isolated tool tests: 22 passed, 0 failures (including five additional tests).
- Production document reply targeted regression: 6 passed, 0 failures.
- Full backend offline run: interrupted after prolonged absence of output; no
  completion count available. Not reported as passed; cause not investigated
  further within this narrowly scoped diagnostic task.
- Additional document workflow run also did not complete (two progress markers,
  no final result); interrupted. It is not counted as a passing regression.
- git diff --check: passed (existing Windows line-ending warnings only).
- Production/policy hashes match the original manifest. Historical input hash
  matches; old A-result and execution claim retained; no B record created.
- Real Azure/Gemini/embedding requests in this diagnostic phase: zero.

## Final engineering confirmation (subsequent bounded investigation)

The earlier incomplete regression is now explained. A verbose, stack-dumping run
located the wait in
`DocumentWorkflowTests.test_document_startup_refuses_sqlite_before_schema_creation`.
`asyncio.run` was constructing Windows ProactorEventLoop; Python's fallback
`socketpair` was blocked in `socket.accept`, before entering application lifespan.
A separate socketpair probe with a three-second socket timeout failed inside the
execution sandbox and passed outside it. No external network/model was involved.
This is a sandbox loopback restriction, not a reproduced application regression.
It does not retroactively establish the cause of the old Gemini failure.

With loopback permitted outside that sandbox, while retaining the existing offline
runner's fake credentials and external-connect guards, full regression passed:
**516 tests, 0 failures/errors, 32.070 seconds**. The diagnostic wrapper has a
90-second hard exit and a 60-second stack dump. No product code or original test
assertion was changed. `work/diagnose-offline-timeout.py` is a local bounded helper,
not a new test framework or production dependency.

Startup inspection confirms the demo starts the same backend venv from `backend/`.
The configured backend model equals the frozen model, `gemini-3.5-flash-lite`;
the available credential source is backend/.env GEMINI_API_KEY. Values are not
stored. Formal generation discovers this through dotenv/SDK; the isolated tool
uses an explicit backend dotenv path/key. Both use the same synchronous Document
generator's request construction and one-attempt SDK configuration. Arbitrary
inherited process overrides could still differ; this is configuration inspection,
not inspection of a running backend's secret environment or live model validation.

A new independent baseline `tk0042_ab_2`, revision `ab-safe-diagnostics-1`, is
prepared at `outputs/draft-attribution/tk0042-ab-2/`. A/B request hashes, case,
knowledge, parameters and human review baseline are unchanged. Only experiment
identity and diagnostic-code revision differ. Old manifest/results/lock remain
untouched. The new manifest records the formal backend venv/cwd/environment
requirement. Offline preflight passes; approval is not_granted and there is no
execution claim or model result for the new experiment.

Future calls should run in the owner's normal local backend environment, not a
network-restricted sandbox, and require new explicit approval. Live key validity,
quota/provider response and the first failed call's actual outcome remain unknown.
No evidence from this engineering check establishes a new 10/15 product blocker.
