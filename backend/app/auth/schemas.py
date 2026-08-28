"""
Pydantic schemas for user authentication.

Uses FastAPI Users base schemas with custom validation rules:
- Email validation via email-validator
- Password minimum 8 characters
"""
import uuid

from fastapi_users import schemas
from pydantic import Field


class UserRead(schemas.BaseUser[uuid.UUID]):
    """Schema for reading user data (API responses)."""

    role: str = "user"


class UserCreate(schemas.BaseUserCreate):
    """Schema for creating a new user.

    Validation:
    - email: Must be valid email format (inherited from BaseUserCreate)
    - password: 8-128 characters

    The length check is a Field constraint rather than a custom ``__init__``.
    An ``__init__`` runs before Pydantic has checked the declared type, so
    ``len(data["password"])`` raised TypeError -- and HTTP 500 -- for
    ``{"password": null}`` or a numeric password, instead of a 422.
    """

    password: str = Field(min_length=8, max_length=128)


class UserUpdate(schemas.BaseUserUpdate):
    """Schema for a user updating their own account.

    Deliberately carries no ``role`` field. FastAPI Users strips its own
    privileged fields (is_superuser/is_active/is_verified) from a self-update,
    but a custom column declared here is passed straight through by
    ``create_update_dict()`` — so declaring ``role`` made ``PATCH /users/me``
    with ``{"role": "site_admin"}`` a one-request path to the admin dashboard.
    Role changes belong to PATCH /api/v1/admin/users/{user_id}/role, which is
    behind require_admin and refuses self-demotion.
    """
