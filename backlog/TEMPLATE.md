# Task brief template

Copy this for every `T-*` file. It must be **self-contained**: an agent should be
able to execute it with only this file + the `owns:` files + the `reads:` context.

```markdown
# T-<id> — <one-line title>

| Field | Value |
|---|---|
| Epic / Story | <epic id> · <story id> |
| Tags | [NEW] / [GAP] / [BASELINE] / [AGENT] |
| Priority | P0 / P1 / P2 |
| Point-bearing | yes/no (is this directly graded quality?) |
| Wave | <wave id from index.yaml> |

**Depends on:** <task IDs that must be merged first> · **Blocks:** <task IDs waiting on this>
**Consumes contracts:** <CONTRACT-* this builds against> · **Freezes contract:** <CONTRACT-* this defines, if any>

### Owns (may edit — exclusive)
- `path/to/file`            ← coordinate if any other dispatchable task lists the same path

### Reads (context to load — and nothing else)
- `SE4ML_PRD_0_Overview.md` §<n>
- `SE4ML_PRD_<epic>_*.md` §<n>

### Build
<2–5 sentences: exactly what to implement. Reference the frozen contract interface,
not a re-invention of it. State the algorithm/approach if the PRD specifies one.>

### Definition of Done (acceptance test)
- **AC-<id>:** <the criterion, copied from the PRD §9, phrased as a runnable assertion>
- Tests: <unit / integration / e2e / stress to add or extend>

### Out of scope
<what this agent must NOT touch — usually neighboring tasks' owned files>
```
