"""Black-box adversarial sweep against the running stack (nginx edge)."""
import json, sys, time, uuid
import httpx

BASE = "http://localhost"
TIMEOUT = httpx.Timeout(30.0)
spec = json.load(open(sys.argv[1]))
PATHS = spec["paths"]

findings = []
def flag(sev, what, detail):
    findings.append((sev, what, detail))
    print("[%s] %s :: %s" % (sev, what, detail), flush=True)

c = httpx.Client(base_url=BASE, timeout=TIMEOUT, follow_redirects=False)

def register(email, pw="Str0ngPassw0rd!x"):
    r = c.post("/auth/jwt/register", json={"email": email, "password": pw})
    if r.status_code not in (201, 400):
        flag("INFO", "register", "%s %s" % (r.status_code, r.text[:200]))
    r = c.post("/auth/jwt/login", data={"username": email, "password": pw})
    if r.status_code != 200:
        print("LOGIN FAIL", r.status_code, r.text[:300]); sys.exit(1)
    tok = r.json()["access_token"]
    me = c.get("/users/me", headers={"Authorization": "Bearer " + tok}).json()
    return tok, me["id"]

sfx = uuid.uuid4().hex[:8]
TOK_A, UID_A = register("atk_a_%s@example.com" % sfx)
TOK_B, UID_B = register("atk_b_%s@example.com" % sfx)
HA = {"Authorization": "Bearer " + TOK_A}
HB = {"Authorization": "Bearer " + TOK_B}
print("users: A=%s B=%s" % (UID_A, UID_B))

PUBLIC = {"/", "/health", "/api/v1/config", "/api/v1/health/model",
          "/auth/jwt/login", "/auth/jwt/register", "/auth/jwt/logout",
          "/auth/jwt/forgot-password", "/auth/jwt/reset-password",
          "/auth/google/authorize", "/auth/google/callback",
          "/api/v1/contact", "/api/v1/analysis/analyze", "/api/v1/feedback",
          "/api/v1/ingestion/upload", "/api/v1/users/avatar/{filename}",
          "/api/v1/forum/media/{ref}"}

GOOD = {"{user_id}": UID_B, "{document_id}": str(uuid.uuid4()), "{run_id}": str(uuid.uuid4()),
        "{post_id}": str(uuid.uuid4()), "{other_user_id}": UID_B, "{recipient_user_id}": UID_B,
        "{target_type}": "post", "{target_id}": str(uuid.uuid4()),
        "{ref}": "blob://inclusify-files/files/" + "a" * 64 + ".png",
        "{filename}": "nope.png", "{id}": UID_B}

def fill(p, table):
    out = p
    for k, v in table.items():
        out = out.replace(k, str(v))
    return out

def body_for(path, method):
    op = PATHS[path].get(method, {})
    rb = op.get("requestBody")
    if not rb:
        return None, None
    ct = rb.get("content", {})
    if "application/json" in ct:
        return "json", {}
    if "application/x-www-form-urlencoded" in ct:
        return "form", {}
    if "multipart/form-data" in ct:
        return "files", None
    return None, None

def call(method, url, headers, kind=None, payload=None, params=None):
    kw = {"headers": headers}
    if params:
        kw["params"] = params
    if kind == "json":
        kw["json"] = payload
    elif kind == "form":
        kw["data"] = payload
    elif kind == "files":
        kw["files"] = {"file": ("x.txt", b"hello world", "text/plain")}
    for attempt in range(6):
        time.sleep(0.09)
        try:
            r = c.request(method.upper(), url, **kw)
        except Exception as e:
            return type("R", (), {"status_code": -1, "text": "EXC %r" % (e,)})()
        # nginx limit_req rejects with 503 (see finding: should be 429) -- back off
        if r.status_code == 503 and "nginx" in r.text[:400]:
            time.sleep(2.5 * (attempt + 1))
            continue
        return r
    return r

# ---------- Phase 1: auth gate ----------
print("\n=== PHASE 1: unauthenticated access to protected endpoints ===")
for path, ops in sorted(PATHS.items()):
    if path in PUBLIC:
        continue
    for method in ops:
        if method not in ("get", "post", "put", "patch", "delete"):
            continue
        url = fill(path, GOOD)
        kind, payload = body_for(path, method)
        r = call(method, url, {}, kind, payload)
        if r.status_code < 400:
            flag("CRIT", "NO-AUTH %s %s" % (method.upper(), path), "status %s without token" % r.status_code)
        elif r.status_code >= 500:
            flag("HIGH", "5xx-noauth %s %s" % (method.upper(), path), "%s %s" % (r.status_code, r.text[:150]))

# ---------- Phase 2: junk path params ----------
print("\n=== PHASE 2: malformed path params (authenticated) ===")
JUNK = ["abc", "0", "-1", "1e999", "%00", "..%2f..%2fetc%2fpasswd", "../../../../etc/passwd",
        "%27%20OR%201%3D1--", "A" * 3000, "null", "true", "%7B%7D",
        "00000000-0000-0000-0000-000000000000", "%D9%A4%D9%A2", "NaN", "%FF%FE"]
for path, ops in sorted(PATHS.items()):
    if "{" not in path:
        continue
    ph = [seg for seg in path.split("/") if seg.startswith("{")]
    for method in ops:
        if method not in ("get", "post", "put", "patch", "delete"):
            continue
        kind, payload = body_for(path, method)
        for junk in JUNK:
            tbl = dict(GOOD)
            tbl.update({k: junk for k in ph})
            url = fill(path, tbl)
            r = call(method, url, HA, kind, payload)
            if r.status_code >= 500 or r.status_code == -1:
                flag("HIGH", "5xx %s %s" % (method.upper(), path),
                     "param=%r -> %s %s" % (junk[:40], r.status_code, r.text[:200]))

# ---------- Phase 3: junk query params ----------
print("\n=== PHASE 3: malformed query params ===")
QJUNK = [{"limit": "abc"}, {"limit": "-1"}, {"limit": "999999999999"}, {"limit": "1e999"},
         {"offset": "-5"}, {"offset": "abc"}, {"page": "0"}, {"days": "-1"}, {"days": "abc"},
         {"cursor": "'; DROP TABLE users;--"}, {"q": "A" * 5000}, {"status": "???"},
         {"limit": "9223372036854775808"}, {"sort": "../../"}]
for path, ops in sorted(PATHS.items()):
    for method in ops:
        if method != "get":
            continue
        url = fill(path, GOOD)
        for q in QJUNK:
            r = call("get", url, HA, params=q)
            if r.status_code >= 500 or r.status_code == -1:
                flag("HIGH", "5xx GET %s" % path, "query=%s -> %s %s" % (q, r.status_code, r.text[:200]))

# ---------- Phase 4: junk JSON bodies ----------
print("\n=== PHASE 4: malformed JSON bodies ===")
BJUNK = [{}, [], "string", 42, None, {"text": 123}, {"text": None}, {"text": ["a"]},
         {"text": {"a": 1}}, {"text": "A" * 200000}, {"title": None, "body": None},
         {"language": 5}, {"private_mode": "yes"}, {"urgent": "maybe"},
         {"__proto__": {"admin": True}}, {"text": "￿퟿"}]
for path, ops in sorted(PATHS.items()):
    for method in ops:
        if method not in ("post", "put", "patch"):
            continue
        kind, _ = body_for(path, method)
        if kind != "json":
            continue
        url = fill(path, GOOD)
        for b in BJUNK:
            r = call(method, url, HA, "json", b)
            if r.status_code >= 500 or r.status_code == -1:
                flag("HIGH", "5xx %s %s" % (method.upper(), path),
                     "body=%r -> %s %s" % (str(b)[:60], r.status_code, r.text[:200]))

# ---------- Phase 5: privilege escalation (regular user -> admin) ----------
print("\n=== PHASE 5: privilege escalation ===")
for path, ops in sorted(PATHS.items()):
    if not (path.startswith("/api/v1/admin") or path.startswith("/users/{")):
        continue
    for method in ops:
        if method not in ("get", "post", "put", "patch", "delete"):
            continue
        kind, payload = body_for(path, method)
        url = fill(path, GOOD)
        # POST /api/v1/admin/ws-ticket is deliberately open to ANY authenticated
        # user: it is the shared mint for both the admin socket and the per-user
        # socket, and it stamps the caller's own role into the ticket. The admin
        # socket then re-checks site_admin against the database before accepting
        # (admin/router.py::admin_ws), which the websocket battery in attack2.py
        # verifies. Not a privilege escalation.
        if path == "/api/v1/admin/ws-ticket":
            continue
        r = call(method, url, HA, kind, {"role": "site_admin"} if kind == "json" else payload)
        if r.status_code < 400:
            flag("CRIT", "PRIVESC %s %s" % (method.upper(), path),
                 "regular user got %s: %s" % (r.status_code, r.text[:150]))
        elif r.status_code >= 500:
            flag("HIGH", "5xx %s %s" % (method.upper(), path), "%s %s" % (r.status_code, r.text[:150]))

print("\n=== DONE: %d findings ===" % len(findings))
for s, w, d in findings:
    print("%s\t%s\t%s" % (s, w, d[:250]))
