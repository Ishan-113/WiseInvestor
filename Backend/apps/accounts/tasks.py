"""Celery asynchronous email tasks for WiseInvestor authentication."""
import logging
import smtplib

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from apps.accounts.constants import OTPPurpose
from common.utilities import mask_email

logger = logging.getLogger(__name__)

_PURPOSE_COPY = {
    OTPPurpose.REGISTER_VERIFY: {
        "subject": "Verify your WiseInvestor account",
        "heading": "Verify your email address",
        "action": "complete your WiseInvestor registration",
    },
    OTPPurpose.LOGIN_OTP: {
        "subject": "Your WiseInvestor sign-in OTP",
        "heading": "Sign-in verification code",
        "action": "sign in to your WiseInvestor account",
    },
    OTPPurpose.PASSWORD_RESET: {
        "subject": "Reset your WiseInvestor password",
        "heading": "Password reset verification code",
        "action": "reset your WiseInvestor account password",
    },
}


@shared_task(
    bind=True,
    name="apps.accounts.tasks.send_otp_email_task",
    max_retries=3,
    default_retry_delay=5,
    # Note: smtplib.SMTPException inherits from OSError, so avoid broad OSError here
    # to prevent retrying permanent auth errors like 535 BadCredentials.
    autoretry_for=(ConnectionRefusedError, TimeoutError, smtplib.SMTPConnectError),
    retry_backoff=True,
)
def send_otp_email_task(
    self,
    email: str,
    otp: str,
    purpose: str,
    user_name: str = "",
) -> dict:
    """
    Send an OTP email via configured Gmail SMTP backend using clean HTML and
    plain-text templates. Never logs the plaintext OTP.
    """
    if (
        settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
        and settings.EMAIL_HOST == "smtp.gmail.com"
    ):
        if getattr(settings, "EMAIL_USE_TLS", False) and getattr(
            settings, "EMAIL_USE_SSL", False
        ):
            raise ValueError(
                "EMAIL_USE_TLS and EMAIL_USE_SSL cannot both be enabled."
            )
        if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
            raise ValueError(
                "EMAIL_HOST_USER and EMAIL_HOST_PASSWORD must be configured in .env for Gmail SMTP."
            )
        if len(settings.EMAIL_HOST_PASSWORD) != 16:
            raise ValueError(
                f"Gmail App Password must be exactly 16 characters (got {len(settings.EMAIL_HOST_PASSWORD)}). "
                "Check EMAIL_HOST_PASSWORD in .env (spaces are stripped automatically)."
            )

    copy = _PURPOSE_COPY.get(
        purpose,
        {
            "subject": "Your WiseInvestor verification code",
            "heading": "Verification code",
            "action": "verify your request",
        },
    )
    expiry_minutes = max(1, int(getattr(settings, "OTP_EXPIRY_SECONDS", 300)) // 60)

    context = {
        "user_name": user_name or "Investor",
        "otp": otp,
        "heading": copy["heading"],
        "action": copy["action"],
        "expiry_minutes": expiry_minutes,
        "purpose": purpose,
    }

    text_body = render_to_string("accounts/emails/otp_email.txt", context)
    html_body = render_to_string("accounts/emails/otp_email.html", context)

    from_email = (
        getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
    ).strip() or getattr(settings, "EMAIL_HOST_USER", "")

    message = EmailMultiAlternatives(
        subject=copy["subject"],
        body=text_body,
        from_email=from_email,
        to=[email],
    )
    message.attach_alternative(html_body, "text/html")
    try:
        sent_count = message.send(fail_silently=False)
    except smtplib.SMTPAuthenticationError as exc:
        logger.error(
            "Gmail SMTP authentication failed while sending OTP to %s (%s). "
            "Verify EMAIL_HOST_USER and your 16-character App Password in .env.",
            mask_email(email),
            type(exc).__name__,
        )
        raise
    except (
        smtplib.SMTPException,
        ConnectionRefusedError,
        TimeoutError,
        OSError,
    ) as exc:
        logger.error(
            "SMTP connection or delivery failed while sending OTP to %s (%s).",
            mask_email(email),
            type(exc).__name__,
        )
        raise

    if not sent_count:
        logger.error(
            "Email backend %s reported 0 sent messages for OTP to %s (purpose=%s).",
            settings.EMAIL_BACKEND,
            mask_email(email),
            purpose,
        )
        raise smtplib.SMTPException(
            "OTP email delivery failed: email backend sent 0 messages."
        )

    logger.info(
        "OTP email dispatched via %s to %s (purpose=%s, sent=%s)",
        settings.EMAIL_BACKEND,
        mask_email(email),
        purpose,
        sent_count,
    )
    return {"delivered": True, "purpose": purpose}
