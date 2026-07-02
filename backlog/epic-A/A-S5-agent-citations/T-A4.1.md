# T-A4.1 — Agent sidecar; classify_span via provider swap (MockLLM local)

| Field | Value |
|---|---|
| Epic / Story | A · A-S5 (Agent sidecar + cited analysis) |
| Tags | [AGENT] |
| Priority | P0 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-A4.2, T-A4.4, T-B2.5, T-B3.2, T-C2.1, T-E6
**Consumes contracts:** — · **Freezes contract:** CONTRACT-AGENT (`run_audit`/`classify_span` provider swap)

### Owns (may edit — exclusive)
- `agent-sidecar/` (the sidecar service)
- `backend/app/modules/analysis/agent_client.py` (new HTTP client to the sidecar)
- `docker-compose.yml` → add the sidecar service (coordinate with T-A1.1/T-A1.4)

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §7 (agent integration, Story A4), §6 (NFR-A3)
- `SE4ML_PRD_0_Overview.md` §4 (agent role), §10 (provider swap)

### Build
Run `inclusify-audit-agent` as a **sidecar service**; the backend calls `run_audit` over HTTP. Provider swap: `LLM_PROVIDER=mock` locally → vLLM on the Azure T4 GPU VM in cloud, **no code change**. **Freezes CONTRACT-AGENT** — Epic B worker (T-B2.5), the mock-delay provider (T-B3.2), Epic C moderation (T-C2.1), and the standalone-agent guard (T-E6) all build on this interface. Sidecar isolation keeps agent deps out of the backend image. The swap point is `backend/app/modules/analysis/llm_client.py` (today calls vLLM via `VLLM_URL`); `classify_span`/`run_audit` live in the **separate** audit-agent repo, reached over HTTP.

### Definition of Done (acceptance test)
- **AC-A5 (sidecar half):** with the sidecar **up**, `run_audit` returns over the frozen interface; with it **down**, `/analyze` still returns via `HybridDetector` (see T-A4.4).
- Tests: integration with MockLLM (deterministic); sidecar-down resilience.

### Out of scope
Persisting citations (T-A4.2), the fallback flag (T-A4.4), the artificial-delay mock (T-B3.2).

## Status — ✅ done (2026-07-02)
Merged in PR #4. MockLLM provider seam shipped; CONTRACT-AGENT frozen. Artificial-delay
mode (T-B3.2) built on this seam.
