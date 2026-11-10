# Local persist-first automatic draft — 2026-10-10

## Scope and workflow

Owner requested automatic drafting after creation (including customer Web Form), failed-only explicit retry, one request at a time, and initial-page-load improvements. No real model call is authorized by the offline implementation tests.

SupportDemo now sets `AUTO_DRAFT_ON_CREATE=true`. Only local Document mode uses this dispatch. Other modes preserve their existing behavior.

`persist_ticket` commits → queue one Starlette background task → return 201 receipt → existing Document RAG workflow → saved draft. The task is owned by the backend, not the customer browser. Neither customer page nor agent refresh starts a second AI request. Optional analysis remains skipped. No changes to generation prompts, embedding, retrieval ranking, quality evaluation, send or resolve rules.

## Duplicate and failure boundaries

- Thread-safe claim per Engine/Ticket in the existing single-process local server.
- Pending/running: UI disabled; API rejects duplicate manual generation with 409.
- Saved draft/resolved: cannot regenerate via this entry.
- Explicit completed failure: manual retry may claim once; no auto retry/fallback.
- Unexpected exception or restart without a saved draft: unknown, no blind retry; manual reply remains possible. Previous unfinished jobs are not automatically recovered.
- This is not a durable/distributed queue. Do not deploy with multiple workers or claim reliable restart recovery. No DB schema changes were made.
- Historical tickets without saved drafts or a current-process task are conservatively unknown in automatic mode; they remain manually usable. No retroactive paid generation.
- Confirmed saved drafts are authoritative even if the original POST response was lost.

## Page loading

- `EntryPage.tsx` lazy-loads customer intake separately from the agent workspace, with an accessible loading state.
- Queue display context is hydrated in at most three bulk SELECTs, not per-ticket source/draft queries. Source text query excludes vectors. Retrieval, ranking and generation evidence are unchanged.
- After generation/polling, GET `/tickets/{id}` reads one ticket instead of downloading the entire queue again.
- Before change, one live read of 39 tickets measured 1079 ms and 276715 bytes. This is one observation, not a benchmark. New live latency is pending backend restart; do not claim a measured speedup from query-count tests alone.

## Validation boundary

New tests cover persist-before-AI, failure preservation, duplicate claims, concurrent retry, restart/unknown refusal, explicit opt-in, closed-ticket protection, dispatch failure, and bulk/single context equivalence without vector display queries. Browser fixtures cover backend-owned progress without POST, create receipt without duplicate trigger, explicit single retry, and unknown outcome read-only refresh.

All model results in these implementation tests are Fake/Mock. Existing TK-0038 live success predates this change and does not validate the new automatic dispatch. New real model and PostgreSQL auto-flow acceptance requires a separate controlled run after restart. Quality evaluation remains deferred.

The frozen quality-engine baseline was not changed. `change_manifest.json` preserves the prior API entrypoint hashes and records this authorized main.py revision; no Gold or quality-engine hash was relaxed.

The zero-model PostgreSQL verification script explicitly disables auto dispatch to avoid accidentally charging while testing manual paths.

## Offline results for this change

- Full backend regression: 494/494 passed.
- Full frontend regression: 69/69 passed (intercepted/Fake API fixtures, not live AI acceptance).
- Target automatic-draft backend tests: 9/9 passed.
- Target frontend lifecycle tests: 11/11 passed, included in the full frontend run.
- ESLint, TypeScript/production build, PowerShell startup syntax check and git diff whitespace check: passed.
- External model calls: 0. No email, migration, commit, push or deployment performed.
- New automatic dispatch against the running PostgreSQL/model environment: not executed; restart and controlled live acceptance remain necessary.
