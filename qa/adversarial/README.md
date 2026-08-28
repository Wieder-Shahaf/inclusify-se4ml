# Adversarial harness

Black-box scripts that attack the running stack the way the course guidelines
say the markers will: many users at once, buttons mashed fast, services quit
half-way, endpoints flooded, wrong types everywhere. They found the defects
fixed on this branch and now serve as regression checks.

They talk to the nginx edge on `http://localhost` only — no imports from the
app, no database access — so they exercise exactly what a marker can reach.

## Running

Bring the stack up with the mock provider (no GPU needed) and the batch limiter
off, since two of the scripts hammer one endpoint from one IP on purpose:

```bash
LLM_PROVIDER=mock MOCK_LLM_DELAY_MS=200 RATE_LIMIT_BATCH_PER_MIN=0 \
  docker compose --profile dev up -d
curl -s http://localhost/openapi.json -o qa/adversarial/openapi.json

pip install httpx websockets
python3 qa/adversarial/attack.py qa/adversarial/openapi.json
python3 qa/adversarial/attack2.py
python3 qa/adversarial/verify.py
```

Each script prints findings as it goes and a summary at the end. A clean run
means: `attack.py` reports 0 findings, `attack2.py` reports only the WebSocket
fan-out line (that is the edge rate limiter refusing 50+ handshakes from one IP
with 429 — the protection working), and every line of `verify.py` says REFUTED.

## What each one covers

| Script | Covers |
|---|---|
| `attack.py` | Walks every operation in `openapi.json`. Unauthenticated access to protected routes, 16 junk values in every path parameter, malformed query parameters, wrong-typed JSON bodies, and a regular user calling every admin route. Flags any 5xx and any unauthenticated 2xx. |
| `attack2.py` | Stateful. Builds real runs, documents, posts, comments and DMs as one user, then has a second and third user reach for them (IDOR), fires concurrent duplicate requests (races), floods the forum (spam limits), uploads hostile files, abuses WebSockets, and abandons a request mid-flight. |
| `verify.py` | The six defects that were confirmed live, as pass/fail regression checks. |
| `pool_starve.py` | Measures whether a slow model call starves the connection pool, A/B against the handler that does it correctly. Needs `MOCK_LLM_DELAY_MS=4000`. |

`pool_starve.py` is the one to re-run if forum write paths change: it is what
showed comments and DMs holding a pool connection across the moderation call
(unrelated request 3.78s, against 0.04s for posts).
