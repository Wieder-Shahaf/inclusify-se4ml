# Epic A — Service Map: Realized Topology (T-A1.5)

Scope: the service topology delivered by Epic A Story A-S1/A-S2 (T-A1.1–T-A1.4,
AC-A1/AC-A6) as it runs from `docker-compose.yml` on `main`, plus **Decision
A1.1** on nginx's role under Azure Container Apps ingress. The cloud mapping
column is the Epic D deployment target (env-var swap only, no code change).

## 1. The map

```
                        ┌─────────────────────────────┐
  browser ── :80 ──────▶│  nginx edge (nginx/)        │   the ONLY public entry
                        │  limit_req 20 r/s, burst 40 │   (CONTRACT-TOPO)
                        └──────┬──────────────┬───────┘
              /api/, /auth, /users,           │  / (everything else)
              /health, /docs                  ▼
                        ┌──────▼───────┐  ┌───────────────┐
                        │ backend ×N   │  │ frontend      │
                        │ FastAPI :8000│  │ Next.js :3000 │
                        │ (stateless)  │  └───────────────┘
                        └┬────┬────┬───┘
        ┌────────────────┘    │    └───────────┬──────────────┐
        ▼                     ▼                ▼              ▼
  ┌───────────┐        ┌───────────┐    ┌────────────┐  ┌──────────────┐
  │ postgres  │        │ redis     │    │ azurite    │  │ vLLM (remote)│
  │ :5432     │        │ :6379     │    │ blob :10000│  │ Azure T4 VM  │
  └───────────┘        └───────────┘    └────────────┘  └──────────────┘
        ▲                     ▲                ▲
        └───────── worker ×M (Arq, same image as backend) ─────── Epic B
```

| Service | Compose profile | Local port exposure | Cloud (Epic D) |
|---|---|---|---|
| nginx | dev + prod | **:80 published** — single public entry | kept as internal edge behind Container Apps ingress (Decision A1.1) |
| backend | dev + prod | `expose: 8000` only — **no published port**; reachable only via the edge | Container App, N replicas |
| worker | dev + prod | none | Container App (scale rules) |
| frontend | dev + prod | :3000 published for dev/OAuth convenience; also served at :80 via the edge | Container App behind ingress |
| postgres | **dev only** | :5432 (dev convenience) | Azure Database for PostgreSQL |
| redis | **dev only** | :6379 (dev convenience) | Azure Cache for Redis |
| azurite | **dev only** | :10000 (dev convenience) | Azure Blob Storage |
| vLLM | not in compose | VNet-only VM; SSH tunnel for local dev | Azure T4 VM, `VLLM_URL` |

## 2. How the AC-A1 properties are realized

- **Single public entry.** The backend publishes no host port (`expose` only);
  every API path (`/api/`, `/auth`, `/users`, `/health`, `/docs`) reaches it
  exclusively through nginx. The frontend keeps :3000 published as a
  deliberate dev/OAuth convenience — only the *scaled* backend tier is
  edge-only.
- **Stateless backend × N.** `docker compose up --scale backend=N` works
  because nginx re-resolves the `backend` service name per request through
  Docker's embedded DNS (`resolver 127.0.0.11`, variable `proxy_pass`),
  round-robining across all N replica IPs instead of pinning the first IP at
  boot. All state lives in postgres/redis/blob; JWTs make auth
  replica-agnostic, and the rate limiter (T-A3.3) is Redis-backed so limits
  hold across replicas.
- **Internal services private (prod).** The prod profile simply omits
  postgres/redis/azurite — in production those are managed Azure services
  reached by connection string; nothing internal is published. The dev
  profile publishes their ports for tooling convenience only.
- **Storage behind a port (AC-A6).** `backend/app/core/blob_storage.py`
  (CONTRACT-BLOB) is the storage seam: Azurite locally, Azure Blob in cloud —
  the swap is one connection-string env var.
- **Analysis provider seam.** The model tier is remote (vLLM over HTTP) behind
  `LLM_PROVIDER` (CONTRACT-AGENT): `vllm` → HybridDetector→vLLM, `mock` →
  MockLLM for local dev/tests. The P3 audit-agent sidecar slots in behind the
  same seam without topology change.

## 3. Decision A1.1 — nginx under Azure Container Apps ingress

**Decision: keep nginx as an explicit internal edge in both environments**,
rather than relying on the platform ingress alone (recorded in
`nginx/nginx.conf` header).

Rationale:
- **Local/cloud parity.** The graded, locally-demonstrable topology (`--scale
  backend=3` behind one entry, AC-A1) is identical to what ships; deployment
  becomes an env swap, not a topology change.
- **Portable coarse rate limit.** `limit_req` (20 r/s + burst 40 per client
  IP) is a first line of defense that travels with the stack; the
  authoritative cross-replica limiter is the Redis one (T-A3.3, NFR-X3).
- **One-line routing evidence.** The upstream split (API paths → backend,
  everything else → frontend) is inspectable in `nginx/nginx.conf` instead of
  spread across platform ingress rules.

Cost accepted: one extra hop and container locally; under Container Apps the
platform ingress still terminates TLS and load-balances to replicas, with
nginx as an internal layer (or bypassable if Epic D measurement shows the hop
matters — the config is isolated in `nginx/`, so removal is not a rewrite).
