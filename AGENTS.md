#

# \# Agent Development Rules

#

# \## Scope

# \- Start with files, symbols, and tests relevant to the task.

# \- Search progressively; expand scope when evidence indicates dependencies.

# \- Do not scan the entire repository by default.

# \- Treat the current code and tests as the source of truth.

#

# \## Implementation

# \- Prefer minimal, maintainable changes consistent with existing architecture.

# \- Use a short plan for cross-module, security-sensitive, or destructive changes.

# \- Do not refactor unrelated code without a justified need.

# \- Confirm before destructive actions, production changes, or new major dependencies.

#

# \## Validation

# \- Run focused tests first, then expand according to change risk.

# \- Never alter tests, expected outputs, quality thresholds, or fixtures merely to make failures pass.

# \- If a test appears incorrect, explain the evidence before proposing a change.

# \- Report failed and unrun tests explicitly.

# \- Never claim external API or live tests passed unless they actually ran.

#

# \## Failure Handling

# \- Diagnose the root cause before modifying code.

# \- Compare new failures with previous evidence.

# \- If similar fixes repeatedly fail without new evidence, stop blind retries and reassess assumptions.

# \- Preserve useful failure evidence without flooding the conversation with logs.

#

# \## Context and Tools

# \- Prefer targeted file reads, bounded searches, focused diffs, and concise test output.

# \- Keep full logs in files; show relevant excerpts when sufficient.

# \- Read additional project documentation only when relevant.

# \- Use subagents only when separation or parallelism adds clear value.

#

# \## Completion

# \- Summarize changed files, behavior, validation, and remaining risks.

# \- Update docs/DEV\_STATE.md only for durable decisions, significant milestones, or unresolved blockers.

# \- Never present a partial or unverified outcome as complete.

#
