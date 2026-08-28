"""Stateful adversarial battery: IDOR, races, WS abuse, spam, upload limits."""
import asyncio, io, json, sys, uuid
import httpx
import websockets

BASE = "http://localhost"
WS = "ws://localhost"
OUT = []


def flag(sev, what, detail):
    OUT.append((sev, what, str(detail)[:400]))
    print("[%s] %s :: %s" % (sev, what, str(detail)[:400]), flush=True)


def ok(what, detail=""):
    print("  ok  %s %s" % (what, str(detail)[:160]), flush=True)


async def mkuser(c, tag):
    email = "b2_%s_%s@example.com" % (tag, uuid.uuid4().hex[:6])
    pw = "Str0ngPassw0rd!x"
    await c.post("/auth/jwt/register", json={"email": email, "password": pw})
    r = await c.post("/auth/jwt/login", data={"username": email, "password": pw})
    tok = r.json()["access_token"]
    h = {"Authorization": "Bearer " + tok}
    me = (await c.get("/users/me", headers=h)).json()
    return {"email": email, "tok": tok, "h": h, "id": me["id"]}


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=60.0) as c:
        A = await mkuser(c, "a")
        B = await mkuser(c, "b")
        print("A=%s\nB=%s" % (A["id"], B["id"]))

        # ---------------- build real resources as A ----------------
        print("\n=== SETUP: A creates resources ===")
        r = await c.post("/api/v1/analysis/analyze", headers=A["h"],
                         json={"text": "They had a sex change operation last year.", "language": "en"})
        print("  analyze ->", r.status_code)
        hist = await c.get("/api/v1/users/me/history", headers=A["h"])
        runs = hist.json()
        run_list = runs.get("analyses") or []
        RUN_A = run_list[0]["run_id"] if run_list else None
        print("  A run_id =", RUN_A)

        files = {"file": ("a.txt", b"They had a sex change operation. " * 40, "text/plain")}
        r = await c.post("/api/v1/ingestion/upload/batch", headers=A["h"],
                         files=[("files", ("a1.txt", b"sexual preference is outdated. " * 30, "text/plain")),
                                ("files", ("a2.txt", b"transgendered people " * 30, "text/plain"))])
        print("  batch upload ->", r.status_code, r.text[:200])
        docs = await c.get("/api/v1/documents", headers=A["h"])
        dl = docs.json()
        dlist = dl.get("documents") or []
        DOC_A = dlist[0]["document_id"] if dlist else None
        print("  A doc_id =", DOC_A)

        r = await c.post("/api/v1/forum/posts", headers=A["h"],
                         data={"title": "Hello from A", "body": "An inclusive workplace tip."})
        POST_A = r.json().get("post_id") if r.status_code < 300 else None
        print("  A post_id =", POST_A, r.status_code)
        if POST_A:
            r = await c.post("/api/v1/forum/posts/%s/comments" % POST_A, headers=A["h"],
                             data={"body": "A comment by A"})
            COMMENT_A = r.json().get("comment_id") if r.status_code < 300 else None
            print("  A comment_id =", COMMENT_A, r.status_code)
        r = await c.post("/api/v1/forum/dm/%s" % B["id"], headers=A["h"],
                         data={"body": "secret message from A to B"})
        print("  A->B DM ->", r.status_code, r.text[:150])

        # ---------------- IDOR: B reaches for A's things ----------------
        print("\n=== IDOR: B accesses A's resources ===")
        C = await mkuser(c, "c")  # third party, not in A<->B conversation
        probes = []
        if RUN_A:
            probes += [("GET", "/api/v1/users/me/history/%s" % RUN_A),
                       ("GET", "/api/v1/users/me/history/%s/report" % RUN_A),
                       ("DELETE", "/api/v1/users/me/history/%s" % RUN_A)]
        if DOC_A:
            probes += [("POST", "/api/v1/documents/%s/cancel" % DOC_A),
                       ("POST", "/api/v1/documents/%s/reanalyze" % DOC_A),
                       ("DELETE", "/api/v1/documents/%s" % DOC_A)]
        for m, p in probes:
            r = await c.request(m, p, headers=B["h"])
            if r.status_code < 400:
                flag("CRIT", "IDOR %s %s" % (m, p), "user B got %s: %s" % (r.status_code, r.text[:200]))
            else:
                ok("%s %s -> %s" % (m, p, r.status_code))

        # third party reads the A<->B conversation
        r = await c.get("/api/v1/forum/dm/%s" % A["id"], headers=C["h"])
        body = r.text
        if "secret message from A to B" in body:
            flag("CRIT", "DM LEAK GET /api/v1/forum/dm/{A}", "user C sees A<->B message: %s" % body[:200])
        else:
            ok("DM thread isolation", "%s len=%d" % (r.status_code, len(body)))

        # B lists documents -> must not contain A's
        r = await c.get("/api/v1/documents", headers=B["h"])
        if DOC_A and DOC_A in r.text:
            flag("CRIT", "GET /api/v1/documents", "B's list contains A's document")
        else:
            ok("document list scoping", r.status_code)

        r = await c.get("/api/v1/users/me/history", headers=B["h"])
        if RUN_A and RUN_A in r.text:
            flag("CRIT", "GET /api/v1/users/me/history", "B's history contains A's run")
        else:
            ok("history scoping", r.status_code)

        # ---------------- double-submit races ----------------
        print("\n=== RACES: concurrent identical requests ===")

        async def burst(n, m, p, headers, **kw):
            rs = await asyncio.gather(*[c.request(m, p, headers=headers, **kw) for _ in range(n)],
                                      return_exceptions=True)
            codes = []
            for r in rs:
                codes.append("EXC:%r" % r if isinstance(r, Exception) else r.status_code)
            return rs, codes

        if POST_A:
            rs, codes = await burst(8, "PUT", "/api/v1/forum/reactions/post/%s" % POST_A,
                                    B["h"], json={"reaction": "like"})
            bad = [x for x in codes if isinstance(x, int) and x >= 500]
            (flag("HIGH", "RACE PUT reactions", "codes=%s" % codes) if bad else ok("reaction race", codes))
            r = await c.get("/api/v1/forum/posts/%s" % POST_A, headers=B["h"])
            print("  post after 8 concurrent likes:", r.text[:300])

        if DOC_A:
            rs, codes = await burst(6, "POST", "/api/v1/documents/%s/cancel" % DOC_A, A["h"])
            bad = [x for x in codes if isinstance(x, int) and x >= 500]
            (flag("HIGH", "RACE POST cancel", "codes=%s" % codes) if bad else ok("cancel race", codes))
            rs, codes = await burst(4, "DELETE", "/api/v1/documents/%s" % DOC_A, A["h"])
            bad = [x for x in codes if isinstance(x, int) and x >= 500]
            (flag("HIGH", "RACE DELETE document", "codes=%s" % codes) if bad else ok("delete race", codes))

        rs, codes = await burst(6, "POST", "/api/v1/forum/posts", A["h"],
                                data={"title": "dup", "body": "same body posted six times at once"})
        bad = [x for x in codes if isinstance(x, int) and x >= 500]
        (flag("HIGH", "RACE POST /forum/posts", "codes=%s" % codes) if bad else ok("post race", codes))

        # concurrent profile PATCH (lost update / 500?)
        rs, codes = await burst(6, "PATCH", "/api/v1/users/me/profile", A["h"],
                                json={"full_name": "Race Name"})
        bad = [x for x in codes if isinstance(x, int) and x >= 500]
        (flag("HIGH", "RACE PATCH profile", "codes=%s" % codes) if bad else ok("profile race", codes))

        # ---------------- app-level spam limits ----------------
        print("\n=== SPAM: rapid repeats (expect 429 from the app, not 5xx) ===")
        codes = []
        for i in range(40):
            r = await c.post("/api/v1/forum/posts", headers=B["h"],
                             data={"title": "spam %d" % i, "body": "spam body %d" % i})
            codes.append(r.status_code)
            if r.status_code >= 500 and "nginx" not in r.text[:200]:
                flag("HIGH", "SPAM POST /forum/posts", "%s %s" % (r.status_code, r.text[:200]))
                break
        print("  post spam codes:", codes)
        if 429 not in codes and not any(x == 503 for x in codes):
            flag("MED", "no app-level post rate limit", "40 posts all accepted: %s" % set(codes))
        codes = []
        for i in range(40):
            r = await c.post("/api/v1/forum/dm/%s" % A["id"], headers=B["h"],
                             data={"body": "dm spam %d" % i})
            codes.append(r.status_code)
        print("  dm spam codes:", codes)
        if 429 not in codes and not any(x == 503 for x in codes):
            flag("MED", "no app-level DM rate limit", "40 DMs all accepted: %s" % set(codes))

        # ---------------- upload edge cases ----------------
        print("\n=== UPLOADS: bad files ===")
        cases = [
            ("empty", ("e.txt", b"", "text/plain")),
            ("exe", ("evil.exe", b"MZ\x90\x00" * 100, "application/octet-stream")),
            ("traversal-name", ("../../../../etc/passwd", b"hello", "text/plain")),
            ("null-name", ("a\x00.txt", b"hello", "text/plain")),
            ("fake-pdf", ("x.pdf", b"not really a pdf at all", "application/pdf")),
            ("huge-txt", ("big.txt", b"A" * (12 * 1024 * 1024), "text/plain")),
            ("no-ext", ("noext", b"hello world", "application/octet-stream")),
        ]
        for name, f in cases:
            try:
                r = await c.post("/api/v1/ingestion/upload", headers=A["h"], files={"file": f})
                if r.status_code >= 500:
                    flag("HIGH", "UPLOAD %s" % name, "%s %s" % (r.status_code, r.text[:200]))
                else:
                    ok("upload %s -> %s" % (name, r.status_code), r.text[:100])
            except Exception as e:
                flag("HIGH", "UPLOAD %s" % name, "client exception %r" % e)

        # ---------------- websockets ----------------
        print("\n=== WEBSOCKETS ===")
        t = (await c.post("/api/v1/admin/ws-ticket", headers=A["h"])).json()["ticket"]

        async def try_ws(url, sends=None, label=""):
            try:
                async with websockets.connect(url, open_timeout=10, close_timeout=5) as w:
                    if sends:
                        for s in sends:
                            await w.send(s)
                    try:
                        msg = await asyncio.wait_for(w.recv(), timeout=2.0)
                        return ("open", msg[:120])
                    except asyncio.TimeoutError:
                        return ("open", "(no message)")
            except Exception as e:
                return ("closed", repr(e)[:200])

        print("  user ticket on ADMIN ws:", await try_ws("%s/api/v1/admin/ws?ticket=%s" % (WS, t)))
        print("  no ticket on ADMIN ws:  ", await try_ws("%s/api/v1/admin/ws" % WS))
        print("  garbage ticket:         ", await try_ws("%s/api/v1/admin/ws/user?ticket=not.a.jwt" % WS))
        print("  http token as ticket:   ", await try_ws("%s/api/v1/admin/ws/user?ticket=%s" % (WS, A["tok"])))
        st, m = await try_ws("%s/api/v1/admin/ws/user?ticket=%s" % (WS, t),
                             sends=["x" * 200000, "{bad json", "\x00\x01\x02"])
        print("  user ws + junk frames:  ", st, m)
        r = await c.get("/health", timeout=15)
        if r.status_code != 200:
            flag("CRIT", "WS junk frames killed backend", r.status_code)
        else:
            ok("backend healthy after junk WS frames")

        # many concurrent sockets
        socks = []
        try:
            for i in range(60):
                t2 = (await c.post("/api/v1/admin/ws-ticket", headers=A["h"])).json()["ticket"]
                socks.append(await websockets.connect("%s/api/v1/admin/ws/user?ticket=%s" % (WS, t2),
                                                      open_timeout=10))
            ok("opened %d concurrent user sockets" % len(socks))
        except Exception as e:
            flag("MED", "WS fanout", "failed at %d sockets: %r" % (len(socks), e))
        for s in socks:
            await s.close()
        r = await c.get("/health", timeout=15)
        ok("health after 60 sockets", r.status_code)

        # abandon mid-request: cancel an in-flight analyze
        print("\n=== ABANDON: client disconnects mid-request ===")
        try:
            task = asyncio.create_task(c.post("/api/v1/analysis/analyze", headers=A["h"],
                                              json={"text": "sexual preference " * 500, "language": "en"}))
            await asyncio.sleep(0.4)
            task.cancel()
            try:
                await task
            except Exception:
                pass
            await asyncio.sleep(1.0)
            r = await c.get("/health", timeout=15)
            ok("health after abandoned analyze", r.status_code)
        except Exception as e:
            flag("MED", "abandon analyze", repr(e))

        print("\n=== SUMMARY: %d findings ===" % len(OUT))
        for s, w, d in OUT:
            print("%s\t%s\t%s" % (s, w, d))


asyncio.run(main())
