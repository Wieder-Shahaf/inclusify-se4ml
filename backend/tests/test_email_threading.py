"""The SMTP send must not run on the event loop.

Regression for the audit finding: smtplib is synchronous, so calling it
directly from an async handler blocked the whole loop. Six concurrent
POST /auth/jwt/forgot-password requests took an unrelated GET /health from
0.002s to 6.88s. Every send now goes through app.core.email.send_message,
which hands the blocking call to a worker thread.
"""
import asyncio
import threading
from email.mime.text import MIMEText

import pytest

from app.core import email as mailer


class _FakeSMTP:
    """Stands in for smtplib.SMTP and records the thread it ran on."""

    seen_thread = None
    seen_timeout = None
    sent = None

    def __init__(self, host, port, timeout=None):
        _FakeSMTP.seen_thread = threading.current_thread()
        _FakeSMTP.seen_timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def sendmail(self, sender, recipients, raw):
        _FakeSMTP.sent = (sender, recipients)


@pytest.mark.asyncio
async def test_send_runs_off_the_event_loop(monkeypatch):
    """The blocking smtplib work happens on a worker thread, not the loop's."""
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    monkeypatch.setattr(mailer.smtplib, "SMTP", _FakeSMTP)

    msg = MIMEText("hello", "plain", "utf-8")
    await mailer.send_message(msg, ["someone@example.com"])

    assert _FakeSMTP.sent == ("bot@example.com", ["someone@example.com"])
    assert _FakeSMTP.seen_thread is not threading.current_thread()


@pytest.mark.asyncio
async def test_socket_timeout_is_always_set(monkeypatch):
    """An unresponsive mail server cannot hold a thread open indefinitely."""
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    monkeypatch.setattr(mailer.smtplib, "SMTP", _FakeSMTP)

    await mailer.send_message(MIMEText("hi"), ["someone@example.com"])

    assert _FakeSMTP.seen_timeout == mailer.SMTP_TIMEOUT_S


@pytest.mark.asyncio
async def test_loop_keeps_serving_while_a_send_is_in_flight(monkeypatch):
    """A slow mail server delays only its own send, not concurrent work."""
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")

    class _SlowSMTP(_FakeSMTP):
        def sendmail(self, sender, recipients, raw):
            import time
            time.sleep(0.4)

    monkeypatch.setattr(mailer.smtplib, "SMTP", _SlowSMTP)

    ticks = 0

    async def heartbeat():
        nonlocal ticks
        for _ in range(20):
            await asyncio.sleep(0.02)
            ticks += 1

    await asyncio.gather(
        mailer.send_message(MIMEText("hi"), ["someone@example.com"]),
        heartbeat(),
    )
    # A blocking send would have starved the heartbeat entirely.
    assert ticks == 20


@pytest.mark.asyncio
async def test_missing_credentials_raise_rather_than_sending(monkeypatch):
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)

    with pytest.raises(RuntimeError):
        await mailer.send_message(MIMEText("hi"), ["someone@example.com"])
