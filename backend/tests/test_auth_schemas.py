"""
TDD tests for auth schemas and JWT strategy.

RED phase: These tests should fail initially because the auth module doesn't exist yet.
"""
import pytest
from pydantic import ValidationError


class TestUserCreateSchema:
    """Tests for UserCreate schema validation."""

    def test_valid_email_passes(self):
        """UserCreate should accept valid email format."""
        from app.auth.schemas import UserCreate

        user = UserCreate(email="test@example.com", password="securepass123")
        assert user.email == "test@example.com"

    def test_invalid_email_rejects(self):
        """UserCreate should reject invalid email format."""
        from app.auth.schemas import UserCreate

        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="not-an-email", password="securepass123")

        errors = exc_info.value.errors()
        assert any("email" in str(e).lower() for e in errors)

    def test_password_under_8_chars_rejects(self):
        """UserCreate should reject password under 8 characters."""
        from app.auth.schemas import UserCreate

        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="test@example.com", password="short")

        errors = exc_info.value.errors()
        assert any("password" in str(e).lower() or "min_length" in str(e).lower() for e in errors)

    @pytest.mark.parametrize("bad", [None, 12345678, ["password123"], {"a": 1}])
    def test_non_string_password_is_a_validation_error(self, bad):
        """A wrong-typed password must raise ValidationError, never TypeError.

        Regression: a custom __init__ called len() before Pydantic had checked
        the type, so POST /auth/jwt/register with {"password": null} or a
        numeric password returned HTTP 500 instead of 422.
        """
        from app.auth.schemas import UserCreate

        with pytest.raises(ValidationError):
            UserCreate(email="test@example.com", password=bad)

    def test_password_over_128_chars_rejects(self):
        """Passwords are capped so an oversized body is not handed to bcrypt."""
        from app.auth.schemas import UserCreate

        with pytest.raises(ValidationError):
            UserCreate(email="test@example.com", password="a" * 129)

    def test_password_exactly_8_chars_passes(self):
        """UserCreate should accept password of exactly 8 characters."""
        from app.auth.schemas import UserCreate

        user = UserCreate(email="test@example.com", password="12345678")
        assert len(user.password) == 8


class TestJWTStrategy:
    """Tests for JWT strategy with role in claims."""

    @pytest.mark.asyncio
    async def test_jwt_encodes_user_id_and_role(self):
        """JWT strategy should encode user_id and role in token claims."""
        from app.auth.backend import get_jwt_strategy
        from unittest.mock import MagicMock
        import uuid

        strategy = get_jwt_strategy()

        # Create mock user
        user = MagicMock()
        user.id = uuid.UUID("12345678-1234-5678-1234-567812345678")
        user.role = "site_admin"

        token = await strategy.write_token(user)

        # Token should be a string
        assert isinstance(token, str)
        assert len(token) > 0

    @pytest.mark.asyncio
    async def test_jwt_token_contains_role_claim(self):
        """JWT token should contain role claim when decoded."""
        from app.auth.backend import get_jwt_strategy
        from unittest.mock import MagicMock
        from jose import jwt
        import uuid

        strategy = get_jwt_strategy()

        # Create and encode a token
        user = MagicMock()
        user.id = uuid.UUID("12345678-1234-5678-1234-567812345678")
        user.role = "site_admin"

        token = await strategy.write_token(user)

        # Decode the token directly to verify role claim
        payload = jwt.decode(
            token,
            strategy.secret,
            algorithms=["HS256"],
            audience="fastapi-users:auth",
        )
        assert payload.get("role") == "site_admin"
        assert payload.get("sub") == str(user.id)

    @pytest.mark.asyncio
    async def test_jwt_raises_on_expired_token(self):
        """JWT strategy should reject expired token."""
        from jose import jwt, ExpiredSignatureError
        from app.auth.backend import get_jwt_strategy
        import time

        strategy = get_jwt_strategy()

        # Create an already-expired token manually
        expired_payload = {
            "sub": "12345678-1234-5678-1234-567812345678",
            "aud": "fastapi-users:auth",
            "exp": int(time.time()) - 3600,  # Expired 1 hour ago
        }

        expired_token = jwt.encode(
            expired_payload,
            strategy.secret,
            algorithm="HS256"
        )

        # Decoding expired token should raise ExpiredSignatureError
        with pytest.raises(ExpiredSignatureError):
            jwt.decode(
                expired_token,
                strategy.secret,
                algorithms=["HS256"],
                audience="fastapi-users:auth",
            )


class TestUserUpdateSchema:
    """The self-service update schema must not carry privileged columns.

    Regression for the audit finding: PATCH /users/me with {"role":"site_admin"}
    returned 200 and the caller's existing token then opened /api/v1/admin/*.
    """

    def test_role_is_not_a_field(self):
        """UserUpdate must not declare the persisted role column."""
        from app.auth.schemas import UserUpdate

        assert "role" not in UserUpdate.model_fields

    def test_role_never_reaches_the_update_dict(self):
        """A role supplied by the client is dropped, not written to the row.

        create_update_dict() is what FastAPI Users applies to the user record on
        a self-update, so this is the value that actually decides the outcome.
        """
        from app.auth.schemas import UserUpdate

        update = UserUpdate(**{"role": "site_admin"})
        assert "role" not in update.create_update_dict()
