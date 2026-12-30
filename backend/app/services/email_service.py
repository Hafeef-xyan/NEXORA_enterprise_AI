"""Send email over SMTP: password reset links and invitations.

Locally, SMTP_HOST points at Mailpit, which keeps every message and
shows it at http://localhost:8025, so nothing leaves the machine.
Messages are plain text plus a simple HTML part; neither contains
anything but the link and what it is for.
"""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailNotConfiguredError(RuntimeError):
    """SMTP_HOST is empty, so no email can be sent."""


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str
    html: str


def is_configured() -> bool:
    return bool(settings.SMTP_HOST.strip())


def send(email: Email) -> None:
    """Send one message. Raises EmailNotConfiguredError or an SMTP error."""

    if not is_configured():
        raise EmailNotConfiguredError("Email is not set up (SMTP_HOST is empty).")

    message = EmailMessage()
    message["From"] = settings.MAIL_FROM
    message["To"] = email.to
    message["Subject"] = email.subject
    message["Message-ID"] = make_msgid(domain="nexora.local")
    message.set_content(email.text)
    message.add_alternative(email.html, subtype="html")

    with smtplib.SMTP(
        settings.SMTP_HOST,
        settings.SMTP_PORT,
        timeout=settings.SMTP_TIMEOUT_SECONDS,
    ) as smtp:
        if settings.SMTP_STARTTLS:
            smtp.starttls()
        if settings.SMTP_USERNAME:
            smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        smtp.send_message(message)


def _html(heading: str, lines: list[str], action: str, url: str, footer: str) -> str:
    paragraphs = "".join(f'<p style="margin:0 0 16px">{escape(line)}</p>' for line in lines)
    return f"""<!doctype html>
<html><body style="margin:0;padding:32px 16px;background:#fafaf7;font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#14181a">
<div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e4e4dc;border-radius:12px;padding:32px">
<p style="margin:0 0 24px;font-weight:600;letter-spacing:.04em">NEXORA</p>
<h1 style="margin:0 0 16px;font-size:20px;line-height:1.3">{escape(heading)}</h1>
{paragraphs}
<p style="margin:24px 0"><a href="{escape(url)}" style="display:inline-block;background:#00463c;color:#ffffff;text-decoration:none;font-weight:600;padding:10px 18px;border-radius:8px">{escape(action)}</a></p>
<p style="margin:0 0 8px;font-size:13px;color:#4e5754">Or paste this address into your browser:</p>
<p style="margin:0 0 24px;font-size:13px;word-break:break-all"><a href="{escape(url)}" style="color:#00463c">{escape(url)}</a></p>
<p style="margin:0;font-size:13px;color:#4e5754">{escape(footer)}</p>
</div></body></html>"""


def password_reset_email(to: str, username: str, url: str, minutes: int) -> Email:
    lines = [
        f"Someone asked to reset the NEXORA password for {username}.",
        f"The link works once, for {minutes} minutes. Setting a new password signs you out on every device.",
    ]
    footer = "If you didn't ask for this, ignore this email; your password stays the same."
    return Email(
        to=to,
        subject="Reset your NEXORA password",
        text="\n\n".join([*lines, f"Reset your password: {url}", footer]),
        html=_html("Reset your password", lines, "Choose a new password", url, footer),
    )


def email_changed_email(to: str, username: str) -> Email:
    """To the old address, so a change its owner didn't expect gets noticed.
    Doesn't name the new address."""

    lines = [
        f"An administrator changed the email address of your NEXORA account {username}.",
        "Password reset links now go to the new address. Your password stays the same.",
    ]
    footer = "If you didn't expect this, tell your administrator."
    url = settings.APP_PUBLIC_URL.rstrip("/")
    return Email(
        to=to,
        subject="Your NEXORA email address was changed",
        text="\n\n".join([*lines, f"Open NEXORA: {url}", footer]),
        html=_html("Your email address was changed", lines, "Open NEXORA", url, footer),
    )


def invite_email(to: str, username: str, url: str, hours: int, invited_by: str | None) -> Email:
    who = f"{invited_by} invited you" if invited_by else "You're invited"
    lines = [
        f"{who} to NEXORA, your company's assistant for sales, finance, operations and inventory data.",
        f"Your username is {username}. Choose a password to finish setting up your account. The link works once, for {hours} hours.",
    ]
    footer = "If you weren't expecting this, ignore this email; no account is set up until you choose a password."
    return Email(
        to=to,
        subject="You're invited to NEXORA",
        text="\n\n".join([*lines, f"Set up your account: {url}", footer]),
        html=_html("Set up your NEXORA account", lines, "Choose a password", url, footer),
    )
