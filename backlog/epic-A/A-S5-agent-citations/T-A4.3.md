# T-A4.3 — Surface citations in the "Why?" UI

| Field | Value |
|---|---|
| Epic / Story | A · A-S5 (Agent sidecar + cited analysis) |
| Tags | [AGENT] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 1 |

**Depends on:** T-A4.2 (citations persisted) · **Blocks:** —
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- `frontend/components/ResultCard.tsx`, `frontend/components/AnnotationSidePanel.tsx` (where findings/suggestions render today)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §5 (FR-A7), §9 (AC-A3)

### Build
The **"Why?" explanation surfaces a citation** when the finding is grounded, or is marked **"unverified"** when not. Read from the persisted citation rows (T-A4.2).

### Definition of Done (acceptance test)
- **AC-A3 (UI half):** grounded findings show their citation; ungrounded findings are clearly marked unverified.
- Tests: component/e2e asserting both states render correctly.

### Out of scope
Citation persistence (T-A4.2), the sidecar (T-A4.1).

## Status — ✅ done (2026-07-04) — PR #27
Removed the hard-coded GLAAD reference faked onto every finding. Citation (or
an explicit "Unverified — no citation" state) rendered in the 'Why?' side
panel, ResultCard, and history finding rows (HE/EN). Component tests cover
cited / unverified / url-less states.
