"""
Tests for forgot-password and reset-password endpoints.

Covers:
- Forgot password for valid email/password user
- Forgot password for nonexistent email → generic 200 (M1, no enumeration)
- Forgot password for Google OAuth user → generic 200 (M1, no email sent)
- Reset password with valid token
- Reset password with invalid token → 400
"""
import os

os.environ["JWT_SECRET"] = "test-secret-key-for-testing-only"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///test_password_reset.db"

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from unittest.mock import MagicMock, AsyncMock, patch

pytest_plugins = ("pytest_asyncio",)


@pytest.fixture
def mock_db_pool():
    pool = MagicMock()
    pool.get_size.return_value = 5
    pool.get_idle_size.return_value = 3
    pool.get_min_size.return_value = 2
    pool.get_max_size.return_value = 10

    mock_conn = MagicMock()
    mock_conn.fetchval = AsyncMock(return_value=1)

    async_ctx = MagicMock()
    async_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    async_ctx.__aexit__ = AsyncMock(return_value=None)
    pool.acquire.return_value = async_ctx
    pool.close = AsyncMock()

    return pool


@pytest.fixture
def mock_redis():
    redis_manager = MagicMock()
    redis_manager.store_refresh_token = AsyncMock()
    redis_manager.validate_refresh_token = AsyncMock(return_value=True)
    redis_manager.invalidate_refresh_token = AsyncMock()
    redis_manager.close = AsyncMock()
    return redis_manager


@pytest_asyncio.fixture
async def test_client(mock_db_pool, mock_redis):
    import app.core.redis as redis_module
    import app.db.connection as connection_module

    with patch.object(redis_module, "init_redis", return_value=mock_redis), patch.object(
        redis_module, "close_redis"
    ), patch.object(connection_module, "create_pool", return_value=mock_db_pool):
        from app.main import app
        from app.auth.users import create_db_and_tables

        await create_db_and_tables()

        app.state.db_pool = mock_db_pool
        app.state.redis = mock_redis

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client

    if os.path.exists("test_password_reset.db"):
        os.remove("test_password_reset.db")


async def register_user(client, email="resetuser@example.com", password="testpass123"):
    """Helper to register a user and return the response."""
    return await client.post(
        "/auth/jwt/register",
        json={"email": email, "password": password},
    )


class TestForgotPassword:
    """Tests for POST /auth/jwt/forgot-password."""

    @pytest.mark.asyncio
    async def test_forgot_password_valid_user(self, test_client):
        """Forgot password for registered email/password user returns 200."""
        await register_user(test_client, email="forgot@example.com")

        response = await test_client.post(
            "/auth/jwt/forgot-password",
            json={"email": "forgot@example.com"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    @pytest.mark.asyncio
    async def test_forgot_password_nonexistent_email(self, test_client):
        """M1: unknown email returns the same generic 200 as a real send —
        no enumeration signal."""
        response = await test_client.post(
            "/auth/jwt/forgot-password",
            json={"email": "nobody@example.com"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    @pytest.mark.asyncio
    async def test_forgot_password_invalid_email_format(self, test_client):
        """Forgot password with invalid email format returns 422."""
        response = await test_client.post(
            "/auth/jwt/forgot-password",
            json={"email": "not-an-email"},
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_forgot_password_oauth_user(self, test_client):
        """M1: forgot password for an OAuth user returns the generic 200."""
        # Register a normal user first, then simulate OAuth by adding an oauth_account
        await register_user(test_client, email="googleuser@example.com")

        # Add OAuth account directly via SQLAlchemy
        from app.auth.users import async_session_maker
        from app.db.models import User, OAuthAccount
        from sqlalchemy import select
        import uuid

        async with async_session_maker() as session:
            result = await session.execute(
                select(User).where(User.email == "googleuser@example.com")
            )
            user = result.unique().scalar_one()

            oauth_account = OAuthAccount(
                id=uuid.uuid4(),
                user_id=user.id,
                oauth_name="google",
                access_token="mock-token",
                account_id="google-123",
                account_email="googleuser@example.com",
            )
            session.add(oauth_account)
            await session.commit()

        response = await test_client.post(
            "/auth/jwt/forgot-password",
            json={"email": "googleuser@example.com"},
        )

        # M1: OAuth-only accounts get the same generic 200 (no email sent).
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


class TestResetPassword:
    """Tests for POST /auth/jwt/reset-password."""

    @pytest.mark.asyncio
    async def test_reset_password_invalid_token(self, test_client):
        """Reset password with invalid token returns 400."""
        response = await test_client.post(
            "/auth/jwt/reset-password",
            json={"token": "invalid-token-xyz", "password": "newpass123"},
        )

        assert response.status_code == 400
        assert response.json()["detail"] == "RESET_PASSWORD_BAD_TOKEN"

    @pytest.mark.asyncio
    async def test_reset_password_full_flow(self, test_client):
        """Full flow: register → forgot password → capture token → reset → login with new password."""
        await register_user(test_client, email="fullflow@example.com", password="oldpass123")

        # Capture the token from the manager callback
        captured_token = {}

        from app.auth.manager import UserManager

        async def capture_token(self, user, token, request=None):
            captured_token["token"] = token

        with patch.object(UserManager, "on_after_forgot_password", capture_token):
            response = await test_client.post(
                "/auth/jwt/forgot-password",
                json={"email": "fullflow@example.com"},
            )
            assert response.status_code == 200

        assert "token" in captured_token

        # Reset password with captured token
        response = await test_client.post(
            "/auth/jwt/reset-password",
            json={"token": captured_token["token"], "password": "newpass456"},
        )
        assert response.status_code == 200

        # Login with new password should succeed
        response = await test_client.post(
            "/auth/jwt/login",
            data={"username": "fullflow@example.com", "password": "newpass456"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 200
        assert "access_token" in response.json()

        # Login with old password should fail
        response = await test_client.post(
            "/auth/jwt/login",
            data={"username": "fullflow@example.com", "password": "oldpass123"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 400


class TestSmtpSend:
    """Reset emails go out via SMTP — the same free Gmail App-Password
    account the contact form uses (Resend was removed: its free tier can't
    email arbitrary recipients without a verified custom domain)."""

    @pytest.mark.asyncio
    async def test_reset_email_sent_via_smtp(self, monkeypatch):
        from app.auth.manager import UserManager

        monkeypatch.setenv("SMTP_USER", "team@example.com")
        monkeypatch.setenv("SMTP_PASSWORD", "app-password")

        smtp_server = MagicMock()
        smtp_cls = MagicMock()
        smtp_cls.return_value.__enter__ = MagicMock(return_value=smtp_server)
        smtp_cls.return_value.__exit__ = MagicMock(return_value=None)
        monkeypatch.setattr("app.auth.manager.smtplib.SMTP", smtp_cls)

        user = MagicMock()
        user.id = "00000000-0000-0000-0000-000000000001"
        user.email = "someone@example.com"

        manager = UserManager.__new__(UserManager)  # skip DB wiring; method under test needs none
        await UserManager.on_after_forgot_password(manager, user, "tok123")

        smtp_server.starttls.assert_called_once()
        smtp_server.login.assert_called_once_with("team@example.com", "app-password")
        (frm, to, body), _ = smtp_server.sendmail.call_args
        assert frm == "team@example.com" and to == ["someone@example.com"]
        # MIMEText(utf-8) base64-encodes the payload — decode before asserting
        import email as email_mod
        decoded = email_mod.message_from_string(body).get_payload(decode=True).decode()
        assert "tok123" in decoded and "reset-password" in decoded

    @pytest.mark.asyncio
    async def test_no_send_when_nothing_configured(self, monkeypatch):
        from app.auth.manager import UserManager

        monkeypatch.delenv("SMTP_USER", raising=False)
        monkeypatch.delenv("SMTP_PASSWORD", raising=False)
        smtp_cls = MagicMock()
        monkeypatch.setattr("app.auth.manager.smtplib.SMTP", smtp_cls)

        user = MagicMock()
        user.id = "00000000-0000-0000-0000-000000000002"
        user.email = "someone@example.com"

        manager = UserManager.__new__(UserManager)
        await UserManager.on_after_forgot_password(manager, user, "tok456")

        smtp_cls.assert_not_called()
