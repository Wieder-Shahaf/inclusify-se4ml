#!/usr/bin/env python3
"""Live forum stress harness (Epic C) — many concurrent users hammering the
forum write paths so OpenTelemetry counters/histograms fire and show up on the
live-demo Grafana dashboard.

Not a locustfile — plain asyncio + httpx (already a backend dep), CI-friendly,
exit 1 if no forum action ever succeeded. Sibling of locustfile_queue_stress.py.

Four real actions, each emitting telemetry via app/core/telemetry/forum_metrics:
  POST /api/v1/forum/posts                 -> inclusify_forum_actions_total{action="post"}
  POST /api/v1/forum/posts/{id}/comments   -> ...{action="comment"}
  PUT  /api/v1/forum/reactions/post|comment/{id}  (like)  -> ...{action="reaction"}
  POST /api/v1/forum/dm/{recipient}        -> ...{action="dm"}
Posts, comments and DMs carry image/video attachments most of the time (the
endpoints accept image/* or video/* only). Moderation (classify) is left
untouched — the lexicon-only fast path runs against a vllm backend with no GPU.

Usage (from backend/, stack + observability already up):
    python loadtests/forum_stress.py                 # 8 users, 120s, via nginx :80
    python loadtests/forum_stress.py --users 15 --duration 180
    python loadtests/forum_stress.py --host http://localhost:8000
"""
import argparse
import asyncio
import random
import time
from collections import Counter

import httpx

# Smallest valid 1x1 PNG (67 bytes) and a minimal MP4 ftyp header. store_media
# validates the content-type header, not the bytes, so these are enough to walk
# the with-media path (upload -> blob) without shipping real megabytes.
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000d49444154789c6360000002000100ffff03000006000557bfabd400"
    "00000049454e44ae426082"
)
MP4_STUB = bytes.fromhex("0000001c66747970697336300000020069736f366d703431") + b"\x00" * 64

MEDIA = [("clip.png", PNG_1X1, "image/png"), ("clip.mp4", MP4_STUB, "video/mp4")]

BENIGN = [
    ("Coming out at work", "Any advice on coming out to a conservative manager? Looking for kind, practical tips."),
    ("Pronoun etiquette", "How do you gently correct people who keep using the wrong pronouns in meetings?"),
    ("Hebrew inclusive language", "אשמח להמלצות על ניסוח מכבד ומכליל בעברית לטקסטים אקדמיים."),
    ("Pride month plans", "What is everyone doing for Pride this year? Sharing local events welcome."),
    ("Supportive book list", "Building a reading list of affirming LGBTQ+ memoirs — what shaped you?"),
    ("Ally questions", "As a new ally, what is the most useful thing I can do day to day?"),
    ("Therapy that gets it", "Looking for affirming therapist recommendations, remote is fine."),
    ("Chosen family", "Grateful thread: tell us about your chosen family and how you found them."),
]
COMMENTS = [
    "This really resonated, thank you for sharing.",
    "Sending solidarity — you are not alone in this.",
    "תודה על השיתוף, זה עזר לי מאוד.",
    "Great question, following for the answers.",
    "Been there. Take it at your own pace.",
    "Adding a resource I found helpful below.",
]
DMS = [
    "Hey! Loved your post, wanted to say hi.",
    "Thanks for the recommendation earlier.",
    "היי, אשמח להתייעץ איתך בהמשך.",
    "Are you going to the meetup this week?",
]


def maybe_media(p=0.7):
    """~70% of writes carry an image or video attachment; else text-only."""
    if random.random() < p:
        name, data, ctype = random.choice(MEDIA)
        return {"file": (name, data, ctype)}
    return None


async def register_and_login(client, email, password):
    """Idempotent: register (ignore 'already exists'), log in, return (auth_header, user_id)."""
    await client.post("/auth/jwt/register", json={"email": email, "password": password})
    r = await client.post(
        "/auth/jwt/login",
        data={"username": email, "password": password},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    r.raise_for_status()
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = await client.get("/users/me", headers=auth)
    me.raise_for_status()
    return auth, me.json()["id"]


def classify(status_code):
    if status_code in (200, 201):
        return "ok"
    if status_code == 422:
        return "moderation_blocked"
    if status_code == 429:
        return "rate_limited"
    return f"other_{status_code}"


async def user_loop(client, auth, user_id, peers, shared, deadline, stats):
    """One virtual user: create posts, then random comment/like/dm until deadline."""
    while time.monotonic() < deadline:
        roll = random.random()
        try:
            if roll < 0.25 or not shared["posts"]:
                title, body = random.choice(BENIGN)
                r = await client.post(
                    "/api/v1/forum/posts",
                    data={"title": title, "body": body}, files=maybe_media(),
                    headers=auth,
                )
                if r.status_code == 201:
                    shared["posts"].append(r.json()["post_id"])
                stats["post"][classify(r.status_code)] += 1

            elif roll < 0.55:
                pid = random.choice(shared["posts"])
                r = await client.post(
                    f"/api/v1/forum/posts/{pid}/comments",
                    data={"body": random.choice(COMMENTS)}, files=maybe_media(),
                    headers=auth,
                )
                if r.status_code == 201:
                    shared["comments"].append(r.json()["comment_id"])
                stats["comment"][classify(r.status_code)] += 1

            elif roll < 0.80:
                if random.random() < 0.5 and shared["comments"]:
                    ttype, tid = "comment", random.choice(shared["comments"])
                else:
                    ttype, tid = "post", random.choice(shared["posts"])
                r = await client.put(
                    f"/api/v1/forum/reactions/{ttype}/{tid}",
                    json={"reaction": "like"},
                    headers=auth,
                )
                stats["reaction"][classify(r.status_code)] += 1

            else:
                recipient = random.choice([p for p in peers if p != user_id] or [user_id])
                r = await client.post(
                    f"/api/v1/forum/dm/{recipient}",
                    data={"body": random.choice(DMS)}, files=maybe_media(),
                    headers=auth,
                )
                stats["dm"][classify(r.status_code)] += 1
        except httpx.HTTPError as e:
            stats["errors"][type(e).__name__] += 1

        await asyncio.sleep(random.uniform(0.3, 1.2))  # human-ish pacing, stays under the 10/min limit


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://localhost", help="edge base URL (nginx :80 by default)")
    ap.add_argument("--users", type=int, default=8)
    ap.add_argument("--duration", type=float, default=120.0, help="seconds; >60 guarantees an OTel export flush")
    ap.add_argument("--password", default="stresstest123")
    args = ap.parse_args()

    print(f"→ target {args.host} | {args.users} users | {args.duration:.0f}s")
    async with httpx.AsyncClient(base_url=args.host, timeout=30.0, follow_redirects=True) as client:
        cfg = (await client.get("/api/v1/config")).json()
        if not cfg.get("forum"):
            raise SystemExit("forum flag is OFF on this backend — nothing to stress")

        creds = [(f"stress_u{i}@loadtest.inclusify", args.password) for i in range(args.users)]
        sessions = await asyncio.gather(*(register_and_login(client, e, p) for e, p in creds))
        peers = [uid for _, uid in sessions]
        print(f"✓ authenticated {len(peers)} users")

        shared = {"posts": [], "comments": []}
        stats = {k: Counter() for k in ("post", "comment", "reaction", "dm")}
        stats["errors"] = Counter()
        deadline = time.monotonic() + args.duration

        await asyncio.gather(*(
            user_loop(client, auth, uid, peers, shared, deadline, stats)
            for auth, uid in sessions
        ))

    print("\n=== forum stress summary ===")
    total_ok = 0
    for action in ("post", "comment", "reaction", "dm"):
        c = stats[action]
        total_ok += c["ok"]
        print(f"  {action:9} {dict(c)}")
    if stats["errors"]:
        print(f"  transport errors: {dict(stats['errors'])}")
    print(f"\n  {total_ok} successful forum actions emitted -> inclusify_forum_actions_total")
    print("  Grafana:    http://localhost:3001  (anon admin)")
    print("  Prometheus: http://localhost:9090")
    print("  PromQL:     sum by (action) (rate(inclusify_forum_actions_total[1m]))")

    # ponytail self-check: a run that produced zero successful writes is a broken
    # demo, not a passing stress test.
    assert total_ok > 0, "no forum action succeeded — check auth / forum flag / backend health"


if __name__ == "__main__":
    asyncio.run(main())
