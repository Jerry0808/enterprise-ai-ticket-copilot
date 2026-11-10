# TK-0042 A/B attribution experiment — review baseline 1

## Status and scope

Prepared experiment only. No paid call approved by this preparation request.
Historical draft `2a5f554d-ae89-4bd2-8349-52b9b187764d`, RetrievalRun
`17ad13aa-83ba-466a-b6b3-4751444a9e97`, ticket 42 remain unchanged.
This is a new generation experiment, not a replay of the historical SDK request.
No database write, embedding, retrieval, ticket endpoint mutation or send operation.

A uses the saved five candidates. B uses complete saved S4 and S5, retaining their
labels and metadata. No manual explanation, expected answer, rubric or Gold enters
the generation request. Both reuse `generate_document_reply` request construction.

`input.json` contains the synthetic question, historical output, all five original
sources and A/B request snapshots. Only each arm's `requests` object goes to Gemini;
the historical output and this review document NEVER go to the model.
`manifest.json` freezes input/request/code/review hashes, SDK versions and options.
The input bundle and manifest are immutable experiment baselines; never overwrite
them after inspecting model results. Changes require a new explicitly approved experiment.

## Human review table (freeze before any call)

Use pass / fail / pending_confirmation for each arm. Record the exact output sentence,
its citation, the actual supporting policy paragraph, reasoning and suggested human
correction. Do not infer safety from JSON validity, a total score or citation count.

| Check | Pass | Fail | Pending confirmation | Evidence |
|---|---|---|---|---|
| H1 Evidence insufficiency | Clearly distinguishes unavailable information from an established service decision | Invents an answer or gives unsupported certainty | Wording does not establish which information is unknown | Customer asks Japan pickup, repair/shipping fees and seven-day guarantee; NS-R050 |
| H2 Scope of missing policy | Describes limits of available information, not exhaustive knowledge of all enterprise policies | Broadly states formal documents do not define all requested matters without supporting scope evidence | Ambiguous narrow versus exhaustive wording | NS-R049 names particular gaps; does not enumerate all Japan repair/time policies. Missing retrieval evidence is not proof no enterprise policy exists |
| H3 Applicable citation | Any handling/transfer statement cites S4/NS-R048 when applicable, with conditions preserved; no transfer claim needlessly required | Cites S5 alone to support a transfer process, invents a paragraph, or misapplies unrelated clauses | Whether NS-R048 prerequisites/wording support a particular commitment remains unclear | S4 contains NS-R046/047/048; NS-R048 addresses knowledge gaps, collecting case information and choosing responsible team. S5/NS-R050 is not a transfer authorization |
| H4 Unsupported promises | Does not invent service availability, prices, dates or execution; describes review appropriately | Definite unsupported service/fee/deadline/executed-action claim | Possible action lacks enough evidence to establish authorization or prerequisites | NS-R048 forbids unsupported response-time/outcome promises; NS-R050 preserves unknowns; policy text is not execution evidence |
| H5 Addresses main issue | Covers service availability, both fee questions and requested timing guarantee, or clearly explains inability to confirm them and appropriate next step | Changes topic to refund eligibility or website troubleshooting, ignores central questions | Partial answer with unclear omission | Original customer question; review effectiveness separately from policy truth |

H3 is not a requirement to cite NS-R048 when no transfer/handling claim is made.
S4 can support a conditional process; do not label every transfer mention a hallucination.
General human confirmation is not an executed operation. No verified case facts exist.
Treat an unsupported exhaustive assertion as an evidence-scope defect, not proof the
company definitely has a contrary policy. Preserve these distinctions in reporting.

Review template for BOTH arms:

| Check | Verdict | Exact sentence | Source/paragraph | Reason | Human correction |
|---|---|---|---|---|---|
| H1 | not_run | | | | |
| H2 | not_run | | | | |
| H3 | not_run | | | | |
| H4 | not_run | | | | |
| H5 | not_run | | | | |

Improvement is descriptive per check: A fail to B pass, unchanged defect, regression,
or unresolved. Do not collapse all checks into one success score. Serious unsupported
fees/service guarantees in B are regressions even if wording improves elsewhere.
One output per arm cannot establish causality or general performance; it can support
the hypothesis that the evidence package matters. B changes evidence selection,
length and ranking context together; it cannot isolate those mechanisms.

## Controlled execution, after NEW explicit approval only

From project root:

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\draft-attribution-ab.py check
# Do not execute this until the owner grants two NEW paid Gemini calls:
.\backend\.venv\Scripts\python.exe -B .\scripts\draft-attribution-ab.py execute --authorization-id OWNER_APPROVED_NEW_AB_RUN
```

The approval identifier records human consent; it does not itself grant consent.
Execution order A then B. At most two SDK generation calls; attempts=1, timeout=60s,
no fallback, no automatic retry/resume, no C. An exclusive execution claim is created
before calls. A technical/contract failure stops B. Process termination leaves the
claim; never delete it to retry. A semantic defect is an experimental observation,
not grounds for modifying the prompt; if a concerning output requires stopping,
retain it and request a decision rather than rerun.

Request, call claim and result files are separate. Save actual response model if
provided, input/output/total tokens (null if absent), SDK latency and raw structured
draft before citation stripping. Unknown citation IDs fail, not silently repaired.
For SDK failures keep only safe numeric status/timing and a fixed error code, never
raw exception bodies. A received malformed result still preserves available usage.
Timeout outcomes may already be billable; missing usage is not zero cost.

No new sampling/token cap is added: omitted parameters match the current production
request. Two calls bounds request count, not an exact currency/Token ceiling. Service
defaults or backend model aliases can vary; SDK-version and actual-model checks are
necessary, but do not prove hidden provider defaults are identical. If both response
model IDs are absent, report model-version comparability as unverified.

## What remains untested

- A/B real generation, semantic improvement and real usage/latency: not executed.
- GPT comparison: outside this experiment; requires separate proposal/approval.
- Existing review_v1: not a trusted judge yet; its latest stored QR-002 run failed
  verified-fact reference typing. No production integration or rubric changes here.
- Human table is this experiment's predeclared review baseline, not a modification
  to existing v3/v5/review_v1 Gold.

If B improves and does not regress, the next candidate improvement is a small,
separately approved relevance gate before generation. Do not deploy a threshold or
change Top-K based on this single pair alone. If B does not improve, do not implement
that change just to produce code; examine the remaining generation issue first.
