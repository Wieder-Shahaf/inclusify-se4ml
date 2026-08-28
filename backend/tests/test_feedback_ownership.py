"""A vote can only be attributed to a run the caller owns.

Regression for the audit finding: run_id and finding_id come from the request
body and were written straight through. Verified live, both a second
authenticated user and an unauthenticated guest got 200 posting a vote against
another user's run_id/finding_id, and those votes appeared in the admin
feedback view.

The vote itself is still recorded -- this endpoint deliberately never fails a
user's vote -- but the run/finding attribution is dropped when it cannot be
proven.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

OWNER_ID = uuid.uuid4()
RUN_ID = uuid.uuid4()
FINDING_ID = uuid.uuid4()


def _payload(**over):
    body = {
        "vote": "down",
        "flagged_text": "sex change",
        "severity": "low",
        "start_idx": 0,
        "end_idx": 10,
        "run_id": str(RUN_ID),
        "finding_id": str(FINDING_ID),
    }
    body.update(over)
    return body


@pytest.fixture
def feedback_probe(test_client, mock_pool, monkeypatch):
    """Returns (client, recorded) where recorded holds the insert kwargs."""
    recorded = {}

    async def _insert(**kwargs):
        recorded.update(kwargs)

    monkeypatch.setattr("app.modules.feedback.router.repo.insert_feedback", _insert)
    monkeypatch.setattr(
        "app.modules.feedback.router.check_rate_limit", AsyncMock(return_value=None)
    )
    return test_client, recorded


@pytest.mark.asyncio
async def test_guest_cannot_attribute_a_vote_to_a_run(feedback_probe):
    client, recorded = feedback_probe

    resp = await client.post("/api/v1/feedback", json=_payload())

    assert resp.status_code == 200
    assert recorded["run_id"] is None
    assert recorded["finding_id"] is None
    # the vote itself is still kept
    assert recorded["vote"] == "down"
    assert recorded["flagged_text"] == "sex change"


@pytest.mark.asyncio
async def test_other_users_run_is_not_attributed(feedback_probe, monkeypatch):
    client, recorded = feedback_probe
    from app.auth.users import current_user_optional
    from app.main import app

    stranger = MagicMock()
    stranger.id = uuid.uuid4()
    app.dependency_overrides[current_user_optional] = lambda: stranger
    monkeypatch.setattr(
        "app.modules.feedback.router.repo.feedback_target_owned_by_user",
        AsyncMock(return_value=False),
    )
    try:
        resp = await client.post("/api/v1/feedback", json=_payload())
    finally:
        app.dependency_overrides.pop(current_user_optional, None)

    assert resp.status_code == 200
    assert recorded["run_id"] is None
    assert recorded["finding_id"] is None


@pytest.mark.asyncio
async def test_owner_keeps_the_attribution(feedback_probe, monkeypatch):
    client, recorded = feedback_probe
    from app.auth.users import current_user_optional
    from app.main import app

    owner = MagicMock()
    owner.id = OWNER_ID
    app.dependency_overrides[current_user_optional] = lambda: owner
    monkeypatch.setattr(
        "app.modules.feedback.router.repo.feedback_target_owned_by_user",
        AsyncMock(return_value=True),
    )
    try:
        resp = await client.post("/api/v1/feedback", json=_payload())
    finally:
        app.dependency_overrides.pop(current_user_optional, None)

    assert resp.status_code == 200
    assert str(recorded["run_id"]) == str(RUN_ID)
    assert str(recorded["finding_id"]) == str(FINDING_ID)


@pytest.mark.asyncio
async def test_vote_without_ids_is_unaffected(feedback_probe):
    """The common guest path -- a vote on an unpersisted analysis -- still works."""
    client, recorded = feedback_probe

    resp = await client.post(
        "/api/v1/feedback", json=_payload(run_id=None, finding_id=None)
    )

    assert resp.status_code == 200
    assert recorded["vote"] == "down"


@pytest.mark.asyncio
async def test_finding_from_a_different_run_is_rejected():
    """feedback_target_owned_by_user requires the finding to belong to the run."""
    from app.db import repository as repo

    conn = MagicMock()
    conn.fetchval = AsyncMock(side_effect=[1, None])  # run owned, finding elsewhere

    assert await repo.feedback_target_owned_by_user(conn, RUN_ID, FINDING_ID, OWNER_ID) is False
