"""
Custom password-reset endpoints with explicit user validation.

Replaces FastAPI Users' built-in /forgot-password + /reset-password router.
The built-in forgot-password silently ignores unknown emails — we return
explicit error codes so the frontend can direct the user to the right action.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from fastapi_users.exceptions import UserNotExists, InvalidResetPasswordToken

from app.auth.users import get_user_manager, UserManager
from app.core.ratelimit import check_rate_limit, client_ip, rl_key

logger = logging.getLogger(__name__)

router = APIRouter()

# H4: guards the email-sending path from being used as a spam/enumeration
# hammer. M1: the response below is generic regardless of this limit.
_FORGOT_PW_RATE_LIMIT = 5
_FORGOT_PW_RATE_WINDOW = 900


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    password: str


@router.post("/forgot-password")
async def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    user_manager: UserManager = Depends(get_user_manager),
):
    """
    Always returns {"status": "ok"} (M1) — an unknown email or an OAuth-only
    account looks identical to a successful reset from the outside, so this
    endpoint can't be used to enumerate registered emails. The real outcome
    (sent / unknown email / OAuth account) is only in the server log.
    """
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    await check_rate_limit(
        redis_client, rl_key("forgot_pw", client_ip(request)), _FORGOT_PW_RATE_LIMIT, _FORGOT_PW_RATE_WINDOW
    )

    try:
        user = await user_manager.get_by_email(body.email)
    except UserNotExists:
        logger.info("Forgot-password: unknown email — returning generic ok")
        return {"status": "ok"}

    # Google OAuth users have no password — they must sign in with Google
    if user.oauth_accounts:
        logger.info("Forgot-password: OAuth-only account — no email sent, returning generic ok")
        return {"status": "ok"}

    await user_manager.forgot_password(user, request)
    return {"status": "ok"}


@router.post("/reset-password")
async def reset_password(
    request: Request,
    body: ResetPasswordRequest,
    user_manager: UserManager = Depends(get_user_manager),
):
    """Validate reset token and set a new password."""
    try:
        await user_manager.reset_password(body.token, body.password, request)
    except InvalidResetPasswordToken:
        raise HTTPException(status_code=400, detail="RESET_PASSWORD_BAD_TOKEN")
    return {"status": "ok"}
