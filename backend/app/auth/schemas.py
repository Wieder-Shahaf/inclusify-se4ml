"""
Pydantic schemas for user authentication.

Uses FastAPI Users base schemas with custom validation rules:
- Email validation via email-validator
- Password minimum 8 characters
"""
import uuid

from fastapi_users import schemas


class UserRead(schemas.BaseUser[uuid.UUID]):
    """Schema for reading user data (API responses)."""

    role: str = "user"


class UserCreate(schemas.BaseUserCreate):
    """Schema for creating a new user.

    Validation:
    - email: Must be valid email format (inherited from BaseUserCreate)
    - password: Minimum 8 characters
    """

    password: str  # Will be validated by field_validator

    def __init__(self, **data):
        # Validate password length before parent init
        if "password" in data and len(data["password"]) < 8:
            from pydantic import ValidationError
            from pydantic_core import InitErrorDetails, PydanticCustomError

            raise ValidationError.from_exception_data(
                "UserCreate",
                [
                    InitErrorDetails(
                        type=PydanticCustomError(
                            "string_too_short",
                            "String should have at least 8 characters",
                        ),
                        loc=("password",),
                        input=data["password"],
                    )
                ],
            )
        super().__init__(**data)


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
