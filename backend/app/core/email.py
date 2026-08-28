"""The one place SMTP is spoken, off the event loop.

``smtplib`` is synchronous. Called straight from an ``async def`` handler it
blocks the whole loop for the duration of connect + STARTTLS + login + send, so
a single slow mail server freezes every other request the process is serving.
Measured before this module existed: six concurrent, unauthenticated
``POST /auth/jwt/forgot-password`` took an unrelated ``GET /health`` from 0.002s
to 6.88s.

Both senders (password reset, contact form) go through ``send_message`` so the
thread hop and the socket timeout can never drift apart again.

# ponytail: asyncio.to_thread uses the default executor (min(32, cpu+4)
# threads). Under a sustained mail flood the sends queue there instead of on
# the loop, which is the point. A dedicated executor or a real job queue only
# if mail volume ever justifies it.
"""
import asyncio
import logging
import os
import smtplib
from email.message import Message
from typing import Sequence

logger = logging.getLogger(__name__)

# Applies to connect and to every subsequent socket operation.
SMTP_TIMEOUT_S = 10.0


def smtp_credentials() -> tuple[str | None, str | None, str, int]:
    """(user, password, host, port) from the environment, as both senders read them."""
    return (
        os.getenv("SMTP_USER"),
        os.getenv("SMTP_PASSWORD"),
        os.getenv("SMTP_HOST", "smtp.gmail.com"),
        int(os.getenv("SMTP_PORT", "587")),
    )


def _send_blocking(host: str, port: int, user: str, password: str,
                   recipients: Sequence[str], raw: str) -> None:
    with smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_S) as server:
        server.starttls()
        server.login(user, password)
        server.sendmail(user, list(recipients), raw)


async def send_message(msg: Message, recipients: Sequence[str]) -> None:
    """Send ``msg`` to ``recipients`` in a worker thread. Raises on failure."""
    user, password, host, port = smtp_credentials()
    if not user or not password:
        raise RuntimeError("SMTP_USER/SMTP_PASSWORD not configured")
    await asyncio.to_thread(_send_blocking, host, port, user, password,
                            recipients, msg.as_string())
