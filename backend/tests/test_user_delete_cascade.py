"""Deleting a user must take that user's data with it (migration 016).

documents.user_id was ON DELETE SET NULL, so DELETE /users/{id} removed the
account and left every document behind with user_id NULL — and with it the
runs, findings and jobs that cascade from the document, plus every stored blob.
The rows belonged to nobody and showed up in no personal area.

The database side is now ON DELETE CASCADE. Blob storage has no foreign key to
cascade along, which is what UserManager.on_before_delete covers.
"""
import uuid
from unittest.mock import MagicMock

import pytest


class _Conn:
    """Minimal asyncpg stand-in: rows for the user's documents, plus the set of
    refs some OTHER user's document also points at."""

    def __init__(self, rows, shared_refs=()):
        self.rows = rows
        self.shared = set(shared_refs)

    async def fetch(self, sql, *args):
        return self.rows

    async def fetchval(self, sql, *args):
        return 1 if args[0] in self.shared else None


class _Pool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self, timeout=None):
        conn = self._conn

        class _Acquire:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False

        return _Acquire()


@pytest.mark.asyncio
async def test_collects_both_text_and_file_refs():
    from app.db import repository as repo

    conn = _Conn([
        {"text_storage_ref": "texts/abc", "file_storage_ref": "files/abc"},
        {"text_storage_ref": "texts/def", "file_storage_ref": None},
    ])
    refs = await repo.blob_refs_owned_only_by_user(conn, uuid.uuid4())
    assert set(refs) == {"texts/abc", "files/abc", "texts/def"}


@pytest.mark.asyncio
async def test_shared_blob_is_kept():
    """Content-addressed: a ref another user's document points at must survive."""
    from app.db import repository as repo

    conn = _Conn(
        [{"text_storage_ref": "texts/shared", "file_storage_ref": None}],
        shared_refs={"texts/shared"},
    )
    assert await repo.blob_refs_owned_only_by_user(conn, uuid.uuid4()) == []


@pytest.mark.asyncio
async def test_user_with_no_documents_yields_nothing():
    from app.db import repository as repo

    assert await repo.blob_refs_owned_only_by_user(_Conn([]), uuid.uuid4()) == []


def _manager():
    from app.auth.manager import UserManager

    return UserManager(MagicMock())


def _request(pool):
    request = MagicMock()
    request.app.state.db_pool = pool
    return request


@pytest.mark.asyncio
async def test_on_before_delete_removes_the_orphaned_blobs(monkeypatch):
    from app.auth import manager as manager_mod

    deleted: list[str] = []

    async def fake_delete(ref):
        deleted.append(ref)

    monkeypatch.setattr(manager_mod.blob_storage, "delete", fake_delete)

    conn = _Conn([{"text_storage_ref": "texts/abc", "file_storage_ref": "files/abc"}])
    user = MagicMock(id=uuid.uuid4())

    await _manager().on_before_delete(user, _request(_Pool(conn)))

    assert set(deleted) == {"texts/abc", "files/abc"}


@pytest.mark.asyncio
async def test_storage_failure_does_not_block_the_deletion(monkeypatch):
    """Best-effort: a leftover blob costs storage. Refusing to delete the
    account the user asked to delete costs a lot more."""
    from app.auth import manager as manager_mod

    async def boom(ref):
        raise RuntimeError("storage down")

    monkeypatch.setattr(manager_mod.blob_storage, "delete", boom)

    conn = _Conn([{"text_storage_ref": "texts/abc", "file_storage_ref": None}])
    await _manager().on_before_delete(MagicMock(id=uuid.uuid4()), _request(_Pool(conn)))


@pytest.mark.asyncio
async def test_missing_pool_does_not_block_the_deletion(monkeypatch):
    from app.auth import manager as manager_mod

    async def unexpected(ref):  # pragma: no cover - must never run
        raise AssertionError("no pool means no refs to delete")

    monkeypatch.setattr(manager_mod.blob_storage, "delete", unexpected)

    await _manager().on_before_delete(MagicMock(id=uuid.uuid4()), _request(None))
