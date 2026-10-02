# Minimal operational logging

`services.operation_logging` writes INFO/WARNING JSON messages to stderr using
the standard Python logger `ticket_copilot.operations`. It configures only that
logger, not the root logger or vendor/framework loggers. No new dependency,
database table, file sink, or hosted service is used.

## Scope and timing

- `ai_analysis`: local protection, analysis and persistence.
- `retrieval`: local protection, document-cache lookup/rebuild, query embedding
  and ranking. `result_count` is the returned candidate count, not confirmed links.
- `knowledge_linking`: linking and verification; `result_count` is verified links.
- `grounded_reply`: local protection, generation, safe rehydration and persistence.
- `pii_guard`: local Ticket-text protection, including failures before an AI stage.
- `ai_workflow`: complete synchronous workflow, including all DB/network work.
- `email_inbound_sync`: provider fetch and committed intake, before AI enrichment.
- `email_outbound_send`: preparation, SMTP submission and send/resolve persistence.

Each event contains `ticket_id`, `stage`, `status` and nonnegative integer
`elapsed_ms`, measured with `perf_counter()`. Inbound batch events use
`ticket_id=null` and fetched/created/duplicate/malformed counts.

Durations include existing retries, cache-lock waits and database work; they are
not isolated provider/network latency. Nested stage timings must not be summed
as though they were independent. A skipped stage has `elapsed_ms=0` because it
was not executed, not because a provider responded instantly.

## Outcome semantics

Success means the operation returned normally, not that an AI answer is correct,
grounded, approved, sent or resolved. Workflow completion requires every existing
stage result to be `succeeded`. A reported failed stage produces
`partial_failure`; otherwise missing evidence/skipped reply produces `incomplete`.
Workflow summary fields retain `analysis_status`, `retrieval_status`, `reply_status`.
Privacy preflight failures appear as `pii_guard` failures before these summary
fields; stages that never ran do not receive fabricated success events.

`smtp_submission=accepted` means SMTP submission was acknowledged, not delivered
or read. A post-send persistence failure logs `status=failed`,
`error_type=persistence_error`, `smtp_submission=accepted`. Do not blindly resend.
Configuration failures before entering an instrumented service are outside its
timing scope; HTTP access/error logs remain the framework's responsibility.

## Privacy and limitations

Only explicit metadata fields are serialized. Never add Ticket text, names,
addresses, Email/provider IDs, prompts, responses, Knowledge content, mappings,
credentials, URLs or exception messages. Error categories inspect types, safe
numeric status codes and explicit causes; unknown errors use a bounded fallback.
No traceback or `exc_info` is attached by this logger.

This is not an audit trail or quality certification. It has no historical state,
retention, search UI, cross-request correlation ID, dashboards, percentiles,
delivery receipts or exactly-once guarantees. It does not sanitize independent
third-party/framework logging or existing manually invoked diagnostic scripts.
