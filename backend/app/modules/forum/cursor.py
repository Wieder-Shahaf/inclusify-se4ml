"""Opaque keyset cursors for the forum's paginated lists.

Why keyset and not OFFSET: the forum is ordered newest-first and people post
while others are reading. With OFFSET, one new row shifts every later row down
by one, so page 2 re-serves the last item of page 1 (a visible duplicate) — and
a deletion does the reverse and skips a row entirely. A cursor names the exact
row the reader stopped at, so concurrent writes cannot move the boundary.

The cursor is (created_at, id), never created_at alone: timestamps tie (a seed
file inserting four posts in one statement gives them the same created_at), and
a non-unique sort key has no stable "next" — the same tie group can repeat or
vanish. The id breaks the tie and makes the ordering total.

Opaque on purpose: base64 of the pair, so callers treat it as a token to echo
back rather than a value to construct. Malformed input is a 422, never a 500 —
this is user-supplied text arriving straight off the query string.
"""
import base64
import binascii
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status

_SEP = "|"


def encode_cursor(created_at: datetime, row_id) -> str:
    """Token naming the last row of a page."""
    raw = f"{created_at.isoformat()}{_SEP}{row_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    """Token -> (created_at, id). Raises 422 on anything malformed."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode()).decode()
        ts_part, _, id_part = raw.partition(_SEP)
        if not id_part:
            raise ValueError("missing id")
        return datetime.fromisoformat(ts_part), UUID(id_part)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid pagination cursor.",
        ) from exc


def page_with_cursor(rows: list, limit: int, ts_key: str, id_key: str) -> tuple[list, str | None]:
    """Split an over-fetched result into (page, next_cursor).

    Callers fetch limit + 1 rows. Getting that extra row back is what proves
    more exist, so the client is never left guessing from "the page was full" —
    which is wrong exactly when the total is a multiple of the page size, and
    would show a Load-more button that yields nothing.
    """
    if len(rows) <= limit:
        return rows, None
    page = rows[:limit]
    last = page[-1]
    return page, encode_cursor(last[ts_key], last[id_key])
