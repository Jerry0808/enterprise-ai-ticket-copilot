# Design QA — Ticket Agent Workspace

- Source visual truth: `outputs/reference-target.png` (original: `C:\Users\Ethan\Desktop\目標5.png`)
- Implementation URL: `http://127.0.0.1:5173/`
- Implementation screenshot: `outputs/ticket-agent-workspace.png`
- Side-by-side comparison: `outputs/visual-qa-comparison.png`
- Viewport: 1600 × 1000 CSS pixels
- Source pixels: 1586 × 992
- Implementation pixels: 1600 × 1000
- Device scale factor: 1
- Density normalization: equal-width responsive scaling in the comparison board; source and implementation aspect ratios differ by less than 0.1%.
- State: Tickets view with open `TK-1048` selected and its AI draft loaded

## Full-view Comparison Evidence

The source and implementation were placed together in `outputs/visual-qa-comparison.png`. The final layout uses 220px Relay navigation, a 300px work queue, a 680px primary human work area, and a 400px supporting AI Copilot rail at 1600 × 1000.

The original customer message is presented before the reply composer in the center pane. AI analysis, existing knowledge results, and deterministic handling steps remain in the right rail. The Human Review notice and explicit approval action are visually adjacent to the draft.

## Focused Region Comparison Evidence

Focused inspection of `outputs/ticket-agent-workspace.png` confirmed:

- Queue: search, four filters with derived counts, restrained active state, customer, ID, time, and priority remain legible.
- Human work area: customer message and AI draft are both visible; the editor uses remaining viewport height without clipping.
- AI Copilot: analysis, user-facing rationale, two qualitative knowledge matches, and recommended handling remain compact and subordinate to the center pane.
- Action area: Save Draft, Human Review language, and `確認並送出` remain visible without horizontal overflow.

## Required Fidelity Surfaces

- Fonts and typography: a local system-first Chinese font stack avoids remote loading failures. Queue, editor, and Copilot labels use an 11–24px hierarchy with comfortable line-height.
- Spacing and layout rhythm: three regions use clear border separation, compact spacing, restrained radii, and no excessive shadow or glass effects.
- Colors and visual tokens: existing Relay navy is preserved; restrained blue denotes selection, AI assistance, and primary action. Neutral surfaces keep the human workspace dominant.
- Image quality and assets: this workspace requires no raster content. Existing Lucide icons are reused consistently; no placeholder illustrations or fabricated image assets were added.
- Copy and content: the end-user UI contains no Mock/LIVE/debug labels, no fake numeric confidence, and no autonomous-send language. It clearly states that a human reviews and sends the response.

## Findings

No actionable P0, P1, or P2 issues remain after the comparison and regression loop.

## Comparison History

### Iteration 1

- [P2] The center composer stopped at its content height, leaving excessive empty space below and weakening the primary human work area.
- [P2] Several queue and Copilot labels were too small relative to the reference's readable enterprise density.
- Fix: made the work area consume available viewport height, allowed the editor to flex, and increased key UI text sizes while retaining compact spacing.
- Post-fix evidence: `outputs/ticket-agent-workspace.png` and `outputs/visual-qa-comparison.png`.

### Iteration 2

- [P1] Open tickets displayed an empty reply editor because an empty `finalResponse` incorrectly won over `aiSuggestedReply` in the UI fallback.
- Fix: restored the intended fallback order and added a browser assertion that the suggested reply is non-empty before editing.
- Post-fix evidence: the complete Playwright regression passed and the final screenshot shows the loaded draft.

### Iteration 3

- [P1] Developer-facing LIVE / Mock service labels and the old resolution wording made the product feel like a demo and blurred AI/human responsibility.
- [P2] Existing persisted tickets could show only one knowledge result, and the remote font import produced browser console network errors.
- Fix: removed developer chrome, changed the final action to `確認並送出`, merged persisted knowledge with deterministic service results, added qualitative relevance labels, and replaced the remote import with a system font stack.
- Post-fix evidence: `outputs/ticket-agent-workspace.png`, `outputs/visual-qa-comparison.png`, and a complete browser regression with zero console errors.

## Browser Regression Evidence

- Dashboard rendered unchanged and initial metrics were verified.
- Ticket selection, search, All/High filters, ticket creation, payment analysis, `KB-PAY-001`, editable reply, Human Review notice, Save Draft, resolution, dashboard metric update, reload persistence, and edited Final Response persistence passed.
- No horizontal page overflow at 1600 × 1000 or 1440 × 900.
- Queue, center editor, and AI rail remained within viewport bounds with no unintended clipping. Measured columns were 300px, 680px, and 400px at 1600 × 1000.
- Browser console errors: 0.
- Page errors: 0.

## Follow-up Polish

- [P3] Persisted browser data created before this pass keeps its original shorter sample message. New/fresh data uses the richer email-style sample; user data is intentionally not overwritten.

final result: passed
