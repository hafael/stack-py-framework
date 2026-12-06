import logging
from typing import Optional

from ..config import AutumSettings, get_settings
from ..i18n import DEFAULT_LOCALE, t

logger = logging.getLogger("autum.email")


def _send_via_resend(
    *,
    api_key: str,
    email_from: str,
    to_email: str,
    subject: str,
    html_content: str,
) -> None:
    try:
        import resend
    except ImportError:
        logger.warning("resend package is not installed; skipping email delivery.")
        return

    resend.api_key = api_key
    resend.Emails.send(
        {
            "from": email_from,
            "to": to_email,
            "subject": subject,
            "html": html_content,
        }
    )


class EmailService:
    """Transactional email sender using Resend when RESEND_API_KEY is configured."""

    @staticmethod
    def _render_card(
        *, title: str, greeting: str, body: str, cta: str, link: str, footer: str
    ) -> str:
        return f"""
        <div style="background-color: #f8fafc; color: #0f172a; padding: 40px; font-family: sans-serif; text-align: center;">
            <div style="max-width: 520px; margin: 0 auto; background: #ffffff; padding: 32px; border-radius: 12px; border: 1px solid #e2e8f0;">
                <h1 style="color: #2563eb; margin-bottom: 16px;">{title}</h1>
                <p style="font-size: 16px;">{greeting}</p>
                <p style="color: #475569; line-height: 1.6;">{body}</p>
                <div style="margin: 32px 0;">
                    <a href="{link}" style="background-color: #2563eb; color: #ffffff; padding: 12px 28px; text-decoration: none; font-weight: bold; border-radius: 8px; display: inline-block;">{cta}</a>
                </div>
                <p style="font-size: 12px; color: #94a3b8;">{footer}</p>
            </div>
        </div>
        """

    @staticmethod
    def send_welcome_email(
        to_email: str,
        username: str,
        language: str = DEFAULT_LOCALE,
        *,
        settings: Optional[AutumSettings] = None,
    ) -> None:
        cfg = settings or get_settings()
        if not cfg.RESEND_API_KEY:
            logger.warning("Resend API Key not found. Skipping email.")
            return

        html_content = EmailService._render_card(
            title=t("emails.welcome_title", locale=language, project_name=cfg.PROJECT_NAME),
            greeting=t("emails.welcome_greeting", locale=language, username=username),
            body=t("emails.welcome_body", locale=language),
            cta=t("emails.welcome_cta", locale=language),
            link=cfg.FRONTEND_URL or "",
            footer=t("emails.welcome_footer", locale=language),
        )
        subject = t("emails.welcome_subject", locale=language, project_name=cfg.PROJECT_NAME)

        try:
            _send_via_resend(
                api_key=cfg.RESEND_API_KEY,
                email_from=cfg.EMAIL_FROM,
                to_email=to_email,
                subject=subject,
                html_content=html_content,
            )
        except Exception as exc:
            logger.error("Error sending welcome email to %s: %s", to_email, exc)

    @staticmethod
    def send_password_recovery_email(
        to_email: str,
        username: str,
        reset_link: str,
        language: str = DEFAULT_LOCALE,
        *,
        settings: Optional[AutumSettings] = None,
    ) -> None:
        cfg = settings or get_settings()
        if not cfg.RESEND_API_KEY:
            logger.warning("Resend API Key not found. Skipping email.")
            return

        html_content = EmailService._render_card(
            title=t("emails.recovery_title", locale=language),
            greeting=t("emails.recovery_greeting", locale=language, username=username),
            body=t("emails.recovery_body", locale=language, project_name=cfg.PROJECT_NAME),
            cta=t("emails.recovery_cta", locale=language),
            link=reset_link,
            footer=t("emails.recovery_footer", locale=language),
        )
        subject = t("emails.recovery_subject", locale=language, project_name=cfg.PROJECT_NAME)

        try:
            _send_via_resend(
                api_key=cfg.RESEND_API_KEY,
                email_from=cfg.EMAIL_FROM,
                to_email=to_email,
                subject=subject,
                html_content=html_content,
            )
        except Exception as exc:
            logger.error("Error sending recovery email to %s: %s", to_email, exc)

    @staticmethod
    def send_verification_email(
        to_email: str,
        username: str,
        verify_link: str,
        language: str = DEFAULT_LOCALE,
        *,
        settings: Optional[AutumSettings] = None,
    ) -> None:
        cfg = settings or get_settings()
        if not cfg.RESEND_API_KEY:
            logger.warning("Resend API Key not found. Skipping email.")
            return

        html_content = EmailService._render_card(
            title=t("emails.verify_title", locale=language),
            greeting=t("emails.verify_greeting", locale=language, username=username),
            body=t("emails.verify_body", locale=language, project_name=cfg.PROJECT_NAME),
            cta=t("emails.verify_cta", locale=language),
            link=verify_link,
            footer=t("emails.verify_footer", locale=language),
        )
        subject = t("emails.verify_subject", locale=language, project_name=cfg.PROJECT_NAME)

        try:
            _send_via_resend(
                api_key=cfg.RESEND_API_KEY,
                email_from=cfg.EMAIL_FROM,
                to_email=to_email,
                subject=subject,
                html_content=html_content,
            )
        except Exception as exc:
            logger.error("Error sending verification email to %s: %s", to_email, exc)
