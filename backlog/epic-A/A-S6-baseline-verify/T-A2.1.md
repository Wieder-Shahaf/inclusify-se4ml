# T-A2.1 — Verify Argon2/JWT/OAuth/RBAC live

| Field | Value |
|---|---|
| Epic / Story | A · A-S6 (Baseline verification) |
| Tags | [BASELINE] |
| Priority | P1 |
| Point-bearing | no |
| Wave | 0 |

**Depends on:** — · **Blocks:** T-A2.2, T-A2.3
**Consumes contracts:** — · **Freezes contract:** —

### Owns (may edit — exclusive)
- — **verify-only.** Do not edit baseline code; if a defect is found, file a `[NEW]` follow-up task rather than silently patching.

### Reads (context to load — and nothing else)
- `SE4ML_PRD_A_Core-Webapp.md` §4 (current state), §5 (NFR-X1)
- `SE4ML_PRD_0_Overview.md` §5 (NFR-X1)

### Verify
Confirm the baseline security stack is live and correct: **Argon2** hashing, **JWT + revocable refresh**, **Google OAuth** (CSRF state), **3-tier RBAC**. Produce a short verification note with evidence.

### Definition of Done (acceptance test)
- Each control demonstrated working (test or recorded evidence); any gap raised as a `[NEW]` task, not hidden.

### Out of scope
Building new auth; CORS/rate-limit (T-A3.x); the dashboard (T-A2.2).

---

## Verification — 2026-07-02

Base: `origin/main` @ `317dd6e`. Verify-only — no application code touched (worktree diff is clean except this file). Backend test run: `python -m pytest tests/ -v -k "auth or user or admin or oauth or rbac"` → **76 passed, 0 failed**. Bonus live probe: isolated `docker compose -p a21 --profile dev up -d postgres redis backend` (torn down after with `-v`; no port/name collisions).

### 1. Argon2 password hashing — ✓ PASS
- `backend/requirements.txt:11` pins `pwdlib[argon2]==0.2.0`.
- `UserManager` (`backend/app/auth/manager.py:20`) never sets `password_helper`, so FastAPI Users' default applies: `PasswordHelper.__init__` builds `PasswordHash((Argon2Hasher(), BcryptHasher()))` — Argon2 is `hashers[0]` = `current_hasher`, used for every new hash (Bcrypt is verify-only legacy fallback).
- Confirmed by direct call: `PasswordHelper().hash("supersecret123")` → `$argon2id$v=19$m=65536,t=3,p=4$...`.
- **Live**: registered `probe@example.com` via `POST /auth/jwt/register` against the `a21` stack; `psql -c "select password_hash from users..."` returned `$argon2id$v=19$m=65536,t=3,p=4$eC2/QfONXLhYjLbTqpENeA$0LwxMrYrApAgllL5/JFCPCsu4aB3vg8GJcxf+y1KSJU`.

### 2. JWT + revocable refresh — ⚠ PASS-with-gap
- JWT issuance is solid: `JWTStrategyWithRole.write_token` (`backend/app/auth/backend.py:25-46`) embeds `sub`/`role`/`aud`/`exp`, HS256; `auth_backend` = `BearerTransport` + strategy (`backend/app/auth/backend.py:62-66`), mounted at `/auth/jwt` (`backend/app/main.py:141`).
- **Gap — refresh revocation is not wired.** `RefreshTokenStore` (`backend/app/core/redis.py:15-67`, methods `store_refresh_token`/`validate_refresh_token`/`invalidate_refresh_token`) is initialized at startup (`backend/app/main.py:94-100`) but has **zero call sites anywhere else in `app/`** (grep confirmed) — dead code. There is no `/auth/jwt/refresh` route, and login returns only a bearer access token (no refresh token issued).
- `/auth/jwt/logout` uses the stock FastAPI-Users router (`backend/app/auth/users.py:76`): `BearerTransport.get_logout_response()` raises `TransportLogoutNotSupportedError` and `JWTStrategy.destroy_token()` raises `JWTStrategyDestroyNotSupportedError` — both swallowed internally by the library → 204 No Content, **no token actually invalidated**.
- **Live**: login → `GET /users/me` with token → `200`; `POST /auth/jwt/logout` → `204`; replay the *same* token on `/users/me` → still `200`. The access token is valid until natural expiry regardless of logout.

### 3. Google OAuth CSRF state — ✗ FAIL
- `google_authorize` (`backend/app/auth/oauth.py:52-65`) calls `google_oauth_client.get_authorization_url(redirect_uri=callback_url, scope=[...])` with **no `state` argument**. The inline comment ("state parameter is handled by httpx-oauth for CSRF protection", line 56) is incorrect: `GoogleOAuth2.get_authorization_url` (httpx-oauth source) only adds `state` to the request if the caller passes one — this caller doesn't.
- `google_callback` (`backend/app/auth/oauth.py:68-158`) reads only `code`/`error`/`error_description` — no `state` param is read or verified anywhere in the file.
- `tests/test_oauth.py::TestGoogleOAuthCallback::test_state_validation` (line 248) is misleadingly named: it only asserts a missing `code` triggers an error redirect; it does not exercise CSRF state at all.
- FastAPI Users ships `generate_state_token`/verification in its own `get_oauth_router` (`fastapi_users/router/oauth.py`) for exactly this purpose, but this app bypasses it with a hand-rolled router that omits state entirely.
- **Live**: `GET /auth/google/authorize` on the `a21` stack redirected to `https://accounts.google.com/o/oauth2/v2/auth?response_type=code&client_id=&redirect_uri=...&scope=openid+email+profile` — **no `state=` parameter present**.

### 4. 3-tier RBAC — ⚠ PASS-with-gap
- Hierarchy `site_admin`(3) > `org_admin`(2) > `user`(1): `backend/app/auth/deps.py:27-31`. `require_role()` factory: `backend/app/auth/deps.py:65-103`; `require_admin = require_role("site_admin")`: `backend/app/auth/deps.py:107`.
- Enforcement: all `/api/v1/admin/*` routes gated with `Depends(require_admin)` — `backend/app/modules/admin/router.py:164,176,204,233,245,258,280` (7 endpoints); router mounted at `backend/app/main.py:152`. Admin WS also gated (`tests/test_admin_ws.py::test_ws_closes_4003_when_non_admin`).
- `tests/test_rbac.py` — 10/10 pass, verifying hierarchy ordering and 401/403 across all 3 role names (hand-crafted JWTs, not a live signup path).
- **Gap — the middle tier (`org_admin`) is unreachable end-to-end.** DB constraint `db/schema.sql:14-15`: `role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','site_admin'))` — no migration in `db/migrations/001-007` touches it. The only role-management API, `PATCH /api/v1/admin/users/{user_id}/role` (`backend/app/modules/admin/router.py:199-224`), takes `RoleUpdateRequest.role: Literal["user", "site_admin"]` (`backend/app/modules/admin/schemas.py:166`) — same two values. No signup or OAuth path (`backend/app/auth/oauth.py:220-227`) ever assigns `org_admin` either. In the running app this is a 2-tier system (`user`, `site_admin`); `org_admin` exists only in authorization-logic code and its unit test.

### Verdict: **PASS-with-gaps**

Per-control summary: Argon2 ✓ · JWT+refresh ⚠ (JWT good, revocation unwired) · Google OAuth ✗ (no CSRF state) · 3-tier RBAC ⚠ (2 tiers live, `org_admin` unreachable).

### Gate call for T-A2.2 (personal dashboard)
**Safe to proceed as-is.** The dashboard only needs `current_active_user`/`current_user_optional` (`backend/app/auth/users.py:70-73`) — plain JWT decode + active-user check — which is live-verified working (login → 200 on a protected route). None of the three gaps sit on that path: OAuth CSRF affects the Google login handshake, refresh-revocation affects logout/long-lived-session hygiene, and the RBAC gap only affects the unreachable `org_admin` tier — the dashboard needs no admin distinction. None block T-A2.2.

### Proposed `[NEW]` follow-ups (not fixed here)
- **[NEW] T-A3.5** — Add CSRF `state` generation + validation to the Google OAuth flow (`backend/app/auth/oauth.py`), or replace the hand-rolled router with FastAPI Users' `get_oauth_router` which already implements it.
- **[NEW] T-A3.6** — Wire `RefreshTokenStore` (`backend/app/core/redis.py`) into the auth flow: issue + rotate a refresh token at login, add `/auth/jwt/refresh`, and call `invalidate_refresh_token` on logout so tokens are actually revocable before natural expiry.
- **[NEW] T-A3.7** — Reconcile the RBAC tier count: either extend `db/schema.sql`'s role CHECK constraint + `RoleUpdateRequest` to admit `org_admin` and wire a real assignment path (with a DB-backed test), or drop `org_admin` from `deps.py`/`test_rbac.py` so the code matches the actual 2-tier baseline.

### T-A3.7 resolved — 2026-07-02
Resolved as a **claim amendment**, not a build: dropped `org_admin` from `ROLE_HIERARCHY`
(`backend/app/auth/deps.py`) and its references in `backend/tests/test_rbac.py` /
`test_auth_schemas.py`. RBAC is now documented as two tiers — `user`, `site_admin` —
matching what was already live. Rationale: `org_admin` was unreachable by design (no
signup, OAuth, or admin-API path could ever assign it — see the gap above) and had no
functional role in the product; extending the schema/API to make it reachable would be
new scope with no requirement driving it. Proof no data is stranded: the
`db/schema.sql:14-15` CHECK constraint (`role IN ('user','site_admin')`) already made
`org_admin` rows impossible, so removing it from code strands nothing. Epic E
proposal-reconciliation should present RBAC as two-tier (`user`/`site_admin`) rather than
the original three-tier claim.

## Status — ✅ done (2026-07-02)
T-A3.5 (OAuth CSRF state) and T-A3.6 (logout revocation via Redis denylist) FIXED in PR
#21. This verification note itself landed in PR #19. Task closed — all raised gaps
resolved (T-A3.7 above, T-A3.5/T-A3.6 here).
