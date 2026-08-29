"""Keyset pagination for the forum feed, comments and DM threads.

The feed fetched a fixed newest-20 with no way to ask for more, so post 21 was
unreachable from the UI; the DM thread did the same at 50, and a post returned
every comment it had. The API grew cursors for all three.

Cursors rather than OFFSET because the forum is written while it is read: with
OFFSET, a post arriving between page 1 and page 2 shifts every later row down
one, so page 2 re-serves the last item of page 1. A cursor names the row the
reader stopped at, so a concurrent write cannot move the boundary.
"""
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.modules.forum.cursor import decode_cursor, encode_cursor, page_with_cursor

TS = datetime(2026, 8, 29, 12, 0, 0)
RID = UUID("11111111-1111-1111-1111-111111111111")


class TestCursorCodec:
    def test_round_trip(self):
        assert decode_cursor(encode_cursor(TS, RID)) == (TS, RID)

    def test_cursor_is_opaque(self):
        """No timestamp or id readable in the token — callers must echo, not build."""
        token = encode_cursor(TS, RID)
        assert "2026" not in token and str(RID) not in token

    @pytest.mark.parametrize(
        "bad",
        [
            "not-base64!!",           # undecodable
            "",                       # empty
            "YWJj",                   # decodes to "abc" — no separator
            "MjAyNi0wOC0yOXxub3QtYS11dWlk",  # valid ts, junk id
        ],
    )
    def test_malformed_cursor_is_422_not_500(self, bad):
        """This arrives straight off the query string; a TA editing the URL must
        get a clean rejection, not a stack trace."""
        with pytest.raises(HTTPException) as exc:
            decode_cursor(bad)
        assert exc.value.status_code == 422


class TestPageSplit:
    @staticmethod
    def _rows(n):
        return [{"created_at": TS + timedelta(seconds=i), "post_id": uuid4()} for i in range(n)]

    def test_short_page_ends_the_list(self):
        rows = self._rows(3)
        page, nxt = page_with_cursor(rows, 5, "created_at", "post_id")
        assert page == rows and nxt is None

    def test_exactly_full_page_still_ends_the_list(self):
        """The reason for over-fetching. A page that is exactly full is
        indistinguishable from 'more exist' unless the server looked ahead —
        so a total that is a multiple of the page size would leave a Load-more
        button that returns nothing."""
        rows = self._rows(5)
        page, nxt = page_with_cursor(rows, 5, "created_at", "post_id")
        assert len(page) == 5 and nxt is None

    def test_over_fetch_yields_cursor_of_last_returned_row(self):
        rows = self._rows(6)
        page, nxt = page_with_cursor(rows, 5, "created_at", "post_id")
        assert len(page) == 5
        # The cursor must name the last row HANDED OUT, not the look-ahead row,
        # or the next page skips one.
        assert decode_cursor(nxt) == (page[-1]["created_at"], page[-1]["post_id"])


class TestOrderingIsTotal:
    """created_at alone is not a stable sort key: seed.sql inserts four posts in
    one statement, so they share a timestamp. Paging a non-unique key can repeat
    or skip a whole tie group, which is why every ORDER BY carries the id."""

    def test_tied_timestamps_are_separated_by_id(self):
        shared = TS
        rows = [{"created_at": shared, "post_id": UUID(int=i)} for i in (3, 2, 1)]
        page, nxt = page_with_cursor(rows, 2, "created_at", "post_id")
        ts, rid = decode_cursor(nxt)
        assert ts == shared
        assert rid == page[-1]["post_id"]  # the id, not the timestamp, moves the boundary
