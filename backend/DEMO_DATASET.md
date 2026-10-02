# Demo Dataset v1（展示資料集第一版）

This is local development tooling, not a product feature or AI result fixture.

## Safe setup

Create `ticket_copilot_demo` once using the local PostgreSQL administrator.
If it already exists, inspect it; never drop or reset it for this script.
Use the same PostgreSQL driver/schema as development.

Set **DEMO_DATABASE_URL** privately in the shell environment, pointing explicitly
to `postgresql+psycopg://<user>:<password>@localhost/<demo_database>`.
Do not put credentials in source control or shell history. The script deliberately
does not derive its target from DATABASE_URL. It rejects SQLite, non-demo database
names, and remote hosts. It prints only the database name, never the URL.

From `backend`, run `.venv/Scripts/python.exe seed_demo_dataset.py` on Windows
(use the equivalent virtual-environment Python on Linux).

The script inspects existing rows before writing, creates only missing tables,
reuses the canonical 30-article seed, and inserts only missing synthetic Ticket
identities (email + subject). Sequential reruns create no duplicates and never
overwrite existing Ticket state or later enrichment. Run only one seed process
at a time: no schema-level uniqueness was added for these tooling identities.
Unrelated existing Tickets or noncanonical KB IDs cause refusal, not deletion.

## What these rows mean

Five fictional customers use example.com addresses. All Tickets start open,
with category Other and blank AI/final-response fields. Prescribed priorities
are seed inputs, not AI inference. No TicketKnowledge links, Gmail identities,
thread context or outbound evidence are fabricated. The short fifth case is
information insufficiency, not a simulated provider failure.

Email-channel inputs are **not** genuine Gmail-ingested messages. They have no
inbound provider context and cannot be sent through the Email send-and-resolve
operation. A resolved Email demonstration must later use real synthetic inbox
intake and explicitly human-approved send; do not fabricate delivery rows.

## Preview without changing development configuration

In a separate backend process set DATABASE_URL to the demo URL and start
`uvicorn main:app --host 127.0.0.1 --port 8001 --lifespan off` after seeding.
For an isolated frontend preview inject VITE_API_BASE_URL=http://127.0.0.1:8001
and use a separate Vite port. Set backend CORS_ORIGINS to that local preview
origin. Do not edit the existing backend .env or frontend source.

No AI or Email call is needed to preview Dashboard, Ticket List and original
messages. AI enrichment is deferred to a later explicitly authorized step.
