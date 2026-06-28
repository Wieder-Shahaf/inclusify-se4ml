# SE4ML PRD — E · Grade Protection

**Epic E** · **Protects all 100 points** · **Priority: continuous → P0 at freeze**
**Status:** Draft v1 · 2026-06-22 · **rev. 2026-06-26** (service map → Azure; agent integration scoped to P3) · **Shared context:** `SE4ML_PRD_0_Overview.md`

---

## 1. Summary
A first-class epic (not cleanup) that converts **"no bugs, on time, well-documented"** into retained points. With **−5 per bug** and **−5 per week late**, defect-hunting, the required report, the demo video, and an on-time freeze are worth more than any additional feature. It also keeps the **standalone agent green** for the parallel AI-Agents course.

## 2. Goals & Non-Goals
**Goals:** (G-E1) zero known bugs at submission; (G-E2) the required report + demo video; (G-E3) on-time submission (freeze before 23 Aug); (G-E4) the AI-Agents standalone artifact stays intact.
**Non-Goals:** new features beyond Epics A–D.

## 3. Grade mapping
Defends the full 100: every bug found = −5, every late week = −5. The **report** is explicitly required (notably the queue write-up, Epic B) and likely part of the extra 10 toward 100 (see Overview R1/Q4).

**Scope note:** SE4ML grades the **provider seam** (Epic A) and the **standalone agent staying green** (E6); **wiring the agent into the seam is a P3 deliverable**, out of SE4ML scope.

## 4. Functional requirements / activities
| ID | Requirement | Tag |
|---|---|---|
| FR-E1 | Reconcile **every proposal claim** to a working, demonstrated feature (kills "missing-feature" bugs). | [NEW] |
| FR-E2 | Full test suite (unit + integration + e2e + **stress** + security) **green** before submission. | [NEW] |
| FR-E3 | **Final report** covering: service map (**Azure: Container Apps + Postgres + Cache for Redis + Blob + T4 vLLM VM**), **queue algorithm + fairness/scalability justification (required)**, moderation + anti-spam design, security/CORS, and the **analysis-provider seam** (noting the agent integration itself is a separate **P3** deliverable). | [NEW] |
| FR-E4 | **Demo video** (proposal's August deliverable). | [NEW] |
| FR-E5 | **Freeze a release tag before 23 Aug**; after freeze, bug-fixes only. | [NEW] |
| FR-E6 | Keep the **standalone agent** (`docker compose up`, MockLLM/Chroma) green for AI-Agents Demo Day (6–20 Jul). *(P3 artifact; wiring the agent into the P2 seam is also P3, not SE4ML-graded.)* | [AGENT] |

## 5. Acceptance criteria (submission-readiness checklist)
- AC-E1: every infographic claim maps to a feature with a passing test or a recorded demo step.
- AC-E2: CI is green on the freeze commit; no open known-bug list.
- AC-E3: report contains the required queue justification and the moderation/anti-spam section.
- AC-E4: demo video recorded and attached.
- AC-E5: release tag created on/before the deadline.
- AC-E6: the audit-agent standalone profile still runs end-to-end (integration didn't regress it).

## 6. Test plan
Run the complete suite (all epics) on the freeze candidate; manual demo run of every proposal claim; a regression pass on the standalone agent.

## 7. Dependencies
All epics (A–D). Runs continuously; intensifies at freeze.

## 8. Risks & mitigations
- Last-minute bugs → continuous testing, not a final-week scramble. - Late submission → freeze with buffer before 23 Aug. - Integration regressing the standalone agent → keep the standalone profile in CI (FR-E6).

## 9. Tasks
- **T-E1** `[NEW]` R1 confirm (is the proposal 70?); weight effort accordingly. *(P2)*
- **T-E2** `[NEW]` Pre-submission bug hunt; reconcile all proposal claims. *(P0 at freeze)*
- **T-E3** `[NEW]` Write the final report (incl. required queue + moderation sections). *(P0)*
- **T-E4** `[NEW]` Record the demo video. *(P1)*
- **T-E5** `[NEW]` Freeze a tag before 23 Aug; bug-fix-only after. *(P0)*
- **T-E6** `[AGENT]` Keep the standalone agent green for AI-Agents Demo Day. *(P1, by mid-Jul)*

## 10. Open questions
Overview Q4 (proposal = 70?). No blocker.
