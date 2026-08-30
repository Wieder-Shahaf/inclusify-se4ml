"""The background warm-up must not let an upload race Docling's lazy init.

The warm-up runs as a background task now (app/main.py's lifespan), so the app
serves while it is still loading weights. DocumentConverter caches its pipeline
on itself and builds it on first convert(), so an upload that fetches the same
cached converter and calls convert() concurrently would race that build. The
converter cache alone does not prevent it: _get_docling_converter releases
_init_lock before returning, and the weights load after that.

Asserted on the invariant rather than on thread interleaving: while the warm-up
is inside convert(), _init_lock must be unavailable to any other thread. A held
lock is never acquirable, so the timeout below bounds how long the test waits to
conclude that — it is not a race window, and the verdict does not depend on
scheduling.
"""
import threading

from app.modules.ingestion import service


def test_init_lock_is_held_while_the_warm_up_converts(monkeypatch):
    reached_convert = threading.Event()
    may_finish = threading.Event()

    class FakeConverter:
        def convert(self, path):
            reached_convert.set()
            assert may_finish.wait(10), "the test never released the warm-up"
            return None

    monkeypatch.setattr(service, "_docling_converters", {})
    monkeypatch.setattr(service, "_hybrid_chunker", object())
    monkeypatch.setattr(service, "_get_docling_converter", lambda force=False: FakeConverter())

    warm = threading.Thread(target=service._warm_up_sync, name="warmup", daemon=True)
    warm.start()
    assert reached_convert.wait(10), "the warm-up never reached convert()"

    # An upload's _get_docling_converter takes _init_lock. From another thread it
    # must not get it while the warm-up is mid-convert.
    acquired = service._init_lock.acquire(timeout=1.0)
    if acquired:
        service._init_lock.release()

    may_finish.set()
    warm.join(timeout=10)
    assert not warm.is_alive(), "the warm-up thread did not finish"

    assert not acquired, (
        "another thread took _init_lock while the warm-up was inside convert() — "
        "an upload would race Docling's lazy pipeline build"
    )
