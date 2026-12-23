"""Secure SMTP reply composition and delivery for Postoffice."""

from __future__ import annotations

import ipaddress
import smtplib
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime, getaddresses, make_msgid, parseaddr
from typing import Any, Optional, cast

from . import member_password


class SMTPConfigurationError(RuntimeError):
    """SMTP is missing required settings or refuses an unsafe connection."""


@dataclass(frozen=True)
class SMTPSettings:
    host: Optional[str]
    port: int = 587
    username: Optional[str] = None
    use_ssl: bool = False
    starttls: bool = True
    from_address: Optional[str] = None
    cafile: Optional[str] = None
    capath: Optional[str] = None
    timeout: int = 15


def build_reply_message(
    *,
    headers: dict[str, Any],
    sender_address: str,
    body: str,
    message_id: Optional[str] = None,
) -> tuple[EmailMessage, str]:
    """Build a threaded, single-recipient RFC 5322 reply without SMTP I/O."""
    if not isinstance(body, str) or not body.strip():
        raise ValueError("reply body must not be empty")
    if len(body.encode("utf-8")) > 64 * 1024:
        raise ValueError("reply body exceeds 64 KiB")

    _sender_name, sender = parseaddr(str(sender_address or ""))
    if not sender or any(char in sender for char in "\r\n"):
        raise ValueError("a valid sender email address is required")

    reply_to = str(headers.get("reply_to") or "").strip()
    original_from = str(headers.get("from_addr") or "").strip()
    address_source = reply_to or original_from
    recipients = [
        address
        for _name, address in getaddresses([address_source])
        if address and "@" in address and not any(char in address for char in "\r\n")
    ]
    if not recipients:
        raise ValueError("the original message has no valid reply recipient")
    recipient = recipients[0]

    original_subject = str(headers.get("subject") or "").strip()
    if original_subject and original_subject.lower().startswith("re:"):
        subject = original_subject
    else:
        subject = f"Re: {original_subject or '(no subject)'}"

    message = EmailMessage(policy=SMTP)
    message["From"] = sender_address
    message["To"] = recipient
    message["Subject"] = subject
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["Message-ID"] = message_id or make_msgid(domain="postoffice.invalid")
    original_message_id = str(headers.get("message_id") or "").strip()
    if original_message_id:
        message["In-Reply-To"] = original_message_id
        references = str(headers.get("references") or "").split()
        if original_message_id not in references:
            references.append(original_message_id)
        message["References"] = " ".join(references[-20:])
    message.set_content(body)
    return message, recipient


def _is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        try:
            addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError:
            return False
        return bool(addresses) and all(
            ipaddress.ip_address(item[4][0]).is_loopback for item in addresses
        )


def send_reply(
    args: Any,
    *,
    moniker: str,
    sender_address: str,
    headers: dict[str, Any],
    body: str,
) -> dict[str, str]:
    """Send a reply through configured SMTP; never send credentials in cleartext."""
    settings = smtp_settings_from_args(args)
    if not settings.host:
        raise SMTPConfigurationError(
            "SMTP is not configured; set postoffice.smtp.host or POSTOFFICE_SMTP_HOST"
        )

    message, recipient = build_reply_message(
        headers=headers,
        sender_address=settings.from_address or sender_address,
        body=body,
    )

    password = None
    if settings.username:
        password = member_password.get_personal_password(
            args,
            moniker,
            "outbound",
            requester_moniker=moniker,
        )
        if password is None or password == "":
            raise SMTPConfigurationError(
                "SMTP authentication is configured but no outbound password is available"
            )

    if not settings.use_ssl and not settings.starttls and not _is_loopback_host(settings.host):
        raise SMTPConfigurationError(
            "Refusing non-TLS SMTP to a non-loopback host; enable STARTTLS or implicit TLS"
        )

    context = ssl.create_default_context(cafile=settings.cafile, capath=settings.capath)
    if settings.use_ssl:
        smtp = smtplib.SMTP_SSL(
            settings.host,
            settings.port,
            timeout=settings.timeout,
            context=context,
        )
    else:
        smtp = smtplib.SMTP(settings.host, settings.port, timeout=settings.timeout)

    with smtp:
        smtp.ehlo()
        if not settings.use_ssl and settings.starttls:
            if not smtp.has_extn("starttls"):
                raise SMTPConfigurationError("SMTP server does not offer STARTTLS")
            smtp.starttls(context=context)
            smtp.ehlo()
        if settings.username:
            smtp.login(settings.username, cast(str, password))
        refused = smtp.send_message(
            message,
            from_addr=settings.from_address or sender_address,
            to_addrs=[recipient],
        )
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)

    return {
        "to": recipient,
        "subject": str(message["Subject"]),
        "message_id": str(message["Message-ID"]),
    }


def smtp_settings_from_args(args: Any) -> SMTPSettings:
    """Build SMTP settings from CLI args; env lookup is a direct-call fallback."""
    import os

    def value(attr: str, env: str, default: Any = None) -> Any:
        setting = getattr(args, attr, None)
        return setting if setting is not None else os.environ.get(env, default)

    def boolean(attr: str, env: str, default: bool) -> bool:
        setting = value(attr, env, default)
        if isinstance(setting, bool):
            return setting
        return str(setting).strip().lower() in {"1", "true", "yes", "on"}

    raw_port = value("smtp_port", "POSTOFFICE_SMTP_PORT", 587)
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        port = 587
    return SMTPSettings(
        host=value("smtp_host", "POSTOFFICE_SMTP_HOST"),
        port=port,
        username=value("smtp_username", "POSTOFFICE_SMTP_USERNAME"),
        use_ssl=boolean("smtp_use_ssl", "POSTOFFICE_SMTP_USE_SSL", False),
        starttls=boolean("smtp_starttls", "POSTOFFICE_SMTP_STARTTLS", True),
        from_address=value("smtp_from_address", "POSTOFFICE_SMTP_FROM_ADDRESS"),
        cafile=value("smtp_cafile", "POSTOFFICE_SMTP_CAFILE"),
        capath=value("smtp_capath", "POSTOFFICE_SMTP_CAPATH"),
    )
