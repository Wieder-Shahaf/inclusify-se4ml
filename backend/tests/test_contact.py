"""Tests for POST /api/v1/contact (D-04).

The contact form emails a fixed, predetermined recipient (CONTACT_RECIPIENT,
else the SMTP account itself) — not the set of site admins, and never an
address taken from user input.
"""
import pytest
from unittest.mock import MagicMock, patch
from httpx import AsyncClient, ASGITransport
from app.main import app


def _smtp_env(monkeypatch, recipient=None):
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-pw")
    if recipient is None:
        monkeypatch.delenv("CONTACT_RECIPIENT", raising=False)
    else:
        monkeypatch.setenv("CONTACT_RECIPIENT", recipient)


@pytest.mark.asyncio
async def test_missing_subject_returns_422():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/contact", data={"message": "hello"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_missing_message_returns_422():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/contact", data={"subject": "hi"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_missing_smtp_creds_returns_500(monkeypatch):
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/contact", data={"subject": "s", "message": "m"})
    assert resp.status_code == 500
    assert "SMTP credentials" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_sends_to_configured_recipient(monkeypatch):
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    with patch("app.modules.contact.router.smtplib.SMTP") as mock_smtp:
        smtp_instance = MagicMock()
        mock_smtp.return_value.__enter__.return_value = smtp_instance
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/contact",
                data={
                    "subject": "s",
                    "message": "m",
                    "sender_name": "Alice",
                    "sender_email": "alice@x.com",
                    "sender_institution": "U",
                },
            )
        assert resp.status_code == 200
        assert resp.json() == {"status": "sent"}
        # sendmail(from_addr, to_addrs, msg) — to_addrs is the fixed recipient
        assert smtp_instance.sendmail.call_args[0][1] == ["team-inbox@gmail.com"]


@pytest.mark.asyncio
async def test_falls_back_to_smtp_user_when_no_recipient(monkeypatch):
    _smtp_env(monkeypatch, recipient=None)  # CONTACT_RECIPIENT unset
    with patch("app.modules.contact.router.smtplib.SMTP") as mock_smtp:
        smtp_instance = MagicMock()
        mock_smtp.return_value.__enter__.return_value = smtp_instance
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/contact", data={"subject": "s", "message": "m"})
        assert resp.status_code == 200
        assert smtp_instance.sendmail.call_args[0][1] == ["sender@gmail.com"]


@pytest.mark.asyncio
async def test_recipient_from_env_not_user_input(monkeypatch):
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    with patch("app.modules.contact.router.smtplib.SMTP") as mock_smtp:
        smtp_instance = MagicMock()
        mock_smtp.return_value.__enter__.return_value = smtp_instance
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/contact",
                data={"subject": "s", "message": "m", "sender_email": "attacker@evil.com"},
            )
        assert resp.status_code == 200
        recipients = smtp_instance.sendmail.call_args[0][1]
        assert recipients == ["team-inbox@gmail.com"]
        assert "attacker@evil.com" not in recipients


@pytest.mark.asyncio
async def test_pdf_attachment_included(monkeypatch):
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    with patch("app.modules.contact.router.smtplib.SMTP") as mock_smtp:
        smtp_instance = MagicMock()
        mock_smtp.return_value.__enter__.return_value = smtp_instance
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            files = {"pdf_attachment": ("r.pdf", b"%PDF-1.4 fake", "application/pdf")}
            resp = await client.post(
                "/api/v1/contact",
                data={"subject": "s", "message": "m"},
                files=files,
            )
        assert resp.status_code == 200
        message_str = smtp_instance.sendmail.call_args[0][2]
        assert "analysis_report.pdf" in message_str


@pytest.mark.asyncio
async def test_crlf_in_subject_rejected(monkeypatch):
    """M7: a CRLF in a header-bound field (subject/sender_name/sender_email)
    is rejected — it could otherwise smuggle extra SMTP headers."""
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/contact",
            data={"subject": "s\r\nBcc: attacker@evil.com", "message": "m"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_invalid_sender_email_rejected(monkeypatch):
    """M7: a malformed sender_email is rejected rather than passed to SMTP."""
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/contact",
            data={"subject": "s", "message": "m", "sender_email": "not-an-email"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_oversized_pdf_rejected(monkeypatch):
    _smtp_env(monkeypatch, recipient="team-inbox@gmail.com")
    big = b"X" * (5 * 1024 * 1024 + 10)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        files = {"pdf_attachment": ("big.pdf", big, "application/pdf")}
        resp = await client.post(
            "/api/v1/contact",
            data={"subject": "s", "message": "m"},
            files=files,
        )
    assert resp.status_code == 413
