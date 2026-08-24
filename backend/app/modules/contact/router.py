"""Contact form router — emails a fixed, predetermined recipient via SMTP.

No auth required: both authenticated and guest users may contact.
Recipient: CONTACT_RECIPIENT (a predetermined Gmail/address), or the SMTP
account itself if unset — never derived from user input. SMTP config via env:
SMTP_HOST (default smtp.gmail.com), SMTP_PORT (default 587, STARTTLS),
SMTP_USER, SMTP_PASSWORD. Gmail requires 2FA + an App Password (not the
account password).
"""
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.ratelimit import check_rate_limit, client_ip, rl_key

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB DoS mitigation

# H4: guards the SMTP send path from abuse.
_CONTACT_RATE_LIMIT = 5
_CONTACT_RATE_WINDOW = 600

_email_adapter = TypeAdapter(EmailStr)


def _reject_crlf(*values: str) -> None:
    """M7: header-injection guard — these values land in SMTP headers
    (Subject/Reply-To via the message text), so a literal CR/LF could smuggle
    extra headers or message content."""
    if any("\r" in v or "\n" in v for v in values):
        raise HTTPException(status_code=422, detail="Field must not contain newlines.")


@router.post("", status_code=200)
async def send_contact(
    request: Request,
    subject: str = Form(..., min_length=1, max_length=300),
    message: str = Form(..., min_length=1, max_length=5000),
    sender_name: str = Form(default=""),
    sender_email: str = Form(default=""),
    sender_institution: str = Form(default=""),
    pdf_attachment: UploadFile = File(default=None),
):
    redis_client = getattr(getattr(request.app.state, "redis", None), "client", None)
    await check_rate_limit(redis_client, rl_key("contact", client_ip(request)), _CONTACT_RATE_LIMIT, _CONTACT_RATE_WINDOW)

    _reject_crlf(subject, sender_name, sender_email)
    if sender_email:
        try:
            _email_adapter.validate_python(sender_email)
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid sender_email.")

    pdf_bytes = None
    if pdf_attachment is not None:
        pdf_bytes = await pdf_attachment.read()
        if len(pdf_bytes) > MAX_PDF_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"PDF attachment exceeds {MAX_PDF_BYTES} bytes",
            )

    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    if not smtp_user or not smtp_password:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="SMTP credentials not configured",
        )

    # Fixed recipient: the predetermined CONTACT_RECIPIENT, else the SMTP account
    # itself (the message lands in that inbox). Never taken from user input, so a
    # form submitter cannot redirect where the mail goes.
    recipient = os.getenv("CONTACT_RECIPIENT") or smtp_user

    msg = MIMEMultipart()
    msg["From"] = smtp_user
    msg["To"] = recipient
    # Reply goes to whoever filled the form, not the sending mailbox.
    if sender_email:
        msg["Reply-To"] = sender_email
    msg["Subject"] = f"[Inclusify Contact] {subject}"
    body_text = (
        f"From: {sender_name or '(guest)'} <{sender_email or '(no email)'}>\n"
        f"Institution: {sender_institution or '(not provided)'}\n\n"
        f"{message}"
    )
    msg.attach(MIMEText(body_text, "plain", "utf-8"))

    if pdf_bytes:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(pdf_bytes)
        encoders.encode_base64(part)
        part.add_header(
            "Content-Disposition",
            'attachment; filename="analysis_report.pdf"',
        )
        msg.attach(part)

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_password)
            server.sendmail(smtp_user, [recipient], msg.as_string())
    except Exception as exc:
        logger.error("SMTP send failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Message could not be sent. Please try again later.",
        )

    return {"status": "sent"}
