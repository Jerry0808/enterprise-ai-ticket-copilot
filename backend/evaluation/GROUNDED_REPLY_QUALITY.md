# Grounded Reply Quality v1

This is a manual **generation** review, not a retrieval evaluation. The five
existing Gold cases and canonical Knowledge content are unchanged. Each quality
context explicitly selects three articles (direct evidence plus adjacent guidance)
and persists those links in **in-memory SQLite** before using the production
redaction, reply generation, safe rehydration and persistence functions.
No development database, analysis, embedding, Email send or Resolve is used.

From `backend`:

```text
.venv\Scripts\python.exe evaluation/evaluate_grounded_reply_quality.py
.venv\Scripts\python.exe evaluation/evaluate_grounded_reply_quality.py --real-call
```

Default is local validation only. Real mode uses the configured generation model,
at most five requests, no automatic SDK retries, and stops at the first failure.
It prints redacted drafts, never mappings, credentials or provider error messages.
Normal unittest discovery never runs this live evaluation.

Single-case selection is also supported: add `--case-id EVAL-017` (or another
ID from grounded_reply_quality_cases.json). Without --real-call this validates
only the selected quality context; with --real-call it generates once using the
same production reply path and attempts=1. Invalid IDs fail before generation.

## Human rubric

Inspect each actual generated draft together with its linked article content.
Do not infer PASS merely because the prompt contains a rule.

| Criterion | PASS condition |
|---|---|
| Professional tone | Polite, natural Traditional Chinese addressed to the customer, not an internal report. |
| Conciseness | No repeated explanation, whole-message retelling or article-by-article summary. Prefer 150–250 Chinese characters; justified shorter/longer answers are acceptable. |
| Answer relevance | Addresses the current issue first; adjacent articles do not distract from it. |
| Knowledge support | Every policy/process assertion can be traced to the supplied articles; uncertainty and conditions remain intact. |
| Unsupported claim | NONE only if no invented deadline, amount, policy, completed action or guarantee is present. Otherwise FOUND. |
| Formatting | Short readable paragraphs separated by a blank line; no headings or unnecessary lists. |
| PII safety | Inspect redacted request at the provider boundary; no raw test PII or mapping. Sensitive placeholders are not rehydrated. Output-only inspection cannot prove request safety. |
| Human-review ready | Customer-facing draft is usable for review, without internal identifiers, tools or claims that sending/operational work has already occurred. |

Report all criteria per case, with reasons for any failure. Do not invent numerical
scores or mark ungenerated cases PASS. Request-boundary tests and the separate
`manual_verify_gemini_boundary.py` dry-run provide privacy regression evidence,
not a claim about a live payload that was never verified.

## Validation record (2026-10-01)

- Five contexts validated locally.
- Real evaluation attempted the first generation request with the configured
  `gemini-3.6-flash` model; generation failed before a draft was available.
- Stopped immediately; no retries, model switch or billing changes.
- No quality rubric verdicts or before/after quality improvement are claimed.
- The initial run intentionally suppressed exception details; its exact provider
  status was not recorded. Future runs report only a safe integer status code.

Prompt instructions and escaped data delimiters are defense in depth, not a
complete prompt-injection filter or factual verifier. Human review remains required.

## Current acceptance status（目前驗收狀態，2026-10-02）

Grounded Reply v1.1 — FROZEN（有據回覆 1.1——已凍結），依專案負責人
於本次 README 整理要求中的確認：EVAL-017、EVAL-002、EVAL-013 已成功
真實生成並完成人工品質檢查。本輪沒有重跑外部呼叫。
上方連線失敗為較早執行記錄，不代表最新負責人確認的狀態。
完整三案草稿、逐項驗收與執行時間尚未歸檔於此儲存庫，應另行保存原始證據；
此處不以提示詞契約測試代替真實生成驗收，也不宣稱零幻覺。
