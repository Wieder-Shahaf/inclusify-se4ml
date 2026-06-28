# T-E6 — Keep standalone agent green for AI-Agents Demo Day

| Field | Value |
|---|---|
| Epic / Story | E · E-S5 (Keep standalone agent green) |
| Tags | [AGENT] |
| Priority | P1 |
| Point-bearing | no (protects the parallel course) |
| Wave | continuous (deadline: 6–20 Jul 2026) |

**Depends on:** T-A4.1 (integration must not regress it) · **Blocks:** —
**Consumes contracts:** CONTRACT-AGENT · **Freezes contract:** —

### Owns (may edit — exclusive)
- the standalone `inclusify-audit-agent` profile + its CI entry

### Reads (context to load — and nothing else)
- `SE4ML_PRD_E_Grade-Protection.md` §4 (FR-E6), §5 (AC-E6)
- `SE4ML_PRD_0_Overview.md` §4 (standalone profile must stay green)

### Activity
Ensure the SE4ML integration does **not regress** the standalone `inclusify-audit-agent` (`docker compose up`, MockLLM/Chroma). Keep its standalone profile in CI as a guard. **Deadline: AI-Agents Demo Day, 6–20 Jul 2026** — earlier than the SE4ML freeze.

### Definition of Done
- **AC-E6:** the audit-agent standalone profile still runs end-to-end (integration didn't regress it).

### Out of scope
The SE4ML-side agent integration (T-A4.1 owns that).
