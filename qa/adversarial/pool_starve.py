"""A/B experiment: does holding a DB pool connection across the moderation LLM
call starve the pool for every other request?

create_post()    -> moderate_or_raise() OUTSIDE pool.acquire()   (control)
create_comment() -> moderate_or_raise() INSIDE  pool.acquire()   (suspect)
send_dm()        -> moderate_or_raise() INSIDE  pool.acquire()   (suspect)

Backend must be running with MOCK_LLM_DELAY_MS=4000 so the model call is slow
and easy to observe. asyncpg pool max_size=10 (backend/app/db/connection.py:38).
"""
import asyncio, time, uuid
import httpx

BASE = "http://localhost"
N = 12  # > pool max_size (10)


async def mkuser(c, i):
    email = "ps_%d_%s@example.com" % (i, uuid.uuid4().hex[:6])
    pw = "Str0ngPassw0rd!x"
    await c.post("/auth/jwt/register", json={"email": email, "password": pw})
    r = await c.post("/auth/jwt/login", data={"username": email, "password": pw})
    tok = r.json()["access_token"]
    h = {"Authorization": "Bearer " + tok}
    me = (await c.get("/users/me", headers=h)).json()
    return {"h": h, "id": me["id"]}


async def timed(c, method, path, **kw):
    t0 = time.monotonic()
    try:
        r = await c.request(method, path, **kw)
        return time.monotonic() - t0, r.status_code
    except Exception as e:
        return time.monotonic() - t0, "EXC %r" % (e,)


async def probe_loop(c, h, stop, label, out):
    """Hammer a plain read-only DB endpoint while the load runs."""
    while not stop.is_set():
        dt, code = await timed(c, "GET", "/api/v1/documents", headers=h)
        out.append((dt, code))
        await asyncio.sleep(0.25)


async def run_phase(c, users, probe_user, label, fire):
    stop = asyncio.Event()
    samples = []
    probe = asyncio.create_task(probe_loop(c, probe_user["h"], stop, label, samples))
    t0 = time.monotonic()
    results = await asyncio.gather(*[fire(u, i) for i, u in enumerate(users)],
                                   return_exceptions=True)
    wall = time.monotonic() - t0
    await asyncio.sleep(0.5)
    stop.set()
    await probe
    codes = [r[1] if isinstance(r, tuple) else "EXC" for r in results]
    lat = [s[0] for s in samples]
    pcodes = sorted({str(s[1]) for s in samples})
    print("\n--- %s ---" % label)
    print("  load: %d concurrent, wall=%.2fs, codes=%s" % (len(users), wall, codes))
    print("  concurrent GET /api/v1/documents while load ran: n=%d  min=%.2fs  max=%.2fs  avg=%.2fs  codes=%s"
          % (len(lat), min(lat), max(lat), sum(lat) / len(lat), pcodes))
    return max(lat)


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=120.0) as c:
        users = [await mkuser(c, i) for i in range(N)]
        probe_user = await mkuser(c, 99)

        # baseline: idle latency of the probe endpoint
        base = []
        for _ in range(6):
            dt, code = await timed(c, "GET", "/api/v1/documents", headers=probe_user["h"])
            base.append(dt)
        print("baseline GET /api/v1/documents (idle): avg=%.3fs max=%.3fs" % (sum(base) / len(base), max(base)))

        # a post to hang comments off
        r = await c.post("/api/v1/forum/posts", headers=users[0]["h"],
                         data={"title": "starvation probe", "body": "a clean body with no blocked terms"})
        post_id = r.json()["post_id"] if r.status_code < 300 and "post_id" in r.text else r.json().get("id")
        print("post created:", r.status_code, post_id)

        # CONTROL: create_post -- moderation outside pool.acquire()
        worst_post = await run_phase(
            c, users, probe_user, "CONTROL  %d concurrent POST /forum/posts (moderation OUTSIDE pool.acquire)" % N,
            lambda u, i: timed(c, "POST", "/api/v1/forum/posts", headers=u["h"],
                               data={"title": "load %d" % i, "body": "clean body number %d" % i}))

        await asyncio.sleep(2)

        # SUSPECT: create_comment -- moderation inside pool.acquire()
        worst_comment = await run_phase(
            c, users, probe_user, "SUSPECT  %d concurrent POST /posts/{id}/comments (moderation INSIDE pool.acquire)" % N,
            lambda u, i: timed(c, "POST", "/api/v1/forum/posts/%s/comments" % post_id, headers=u["h"],
                               data={"body": "clean comment number %d" % i}))

        await asyncio.sleep(2)

        # SUSPECT: send_dm -- moderation inside pool.acquire()
        worst_dm = await run_phase(
            c, users, probe_user, "SUSPECT  %d concurrent POST /forum/dm/{id} (moderation INSIDE pool.acquire)" % N,
            lambda u, i: timed(c, "POST", "/api/v1/forum/dm/%s" % probe_user["id"], headers=u["h"],
                               data={"body": "clean dm number %d" % i}))

        print("\n=== VERDICT ===")
        print("worst unrelated-request latency during POST /forum/posts    : %.2fs" % worst_post)
        print("worst unrelated-request latency during POST .../comments    : %.2fs" % worst_comment)
        print("worst unrelated-request latency during POST /forum/dm/{id}  : %.2fs" % worst_dm)


asyncio.run(main())
