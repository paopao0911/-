"""Email delivery service supporting Render-friendly HTTPS providers (Apps Script Gmail bridge, Brevo, Resend) and SMTP."""

from __future__ import annotations

import asyncio
import os
import re
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx


class EmailDeliveryError(Exception):
    """Raised when an email provider is misconfigured or fails to deliver."""


def _parse_sender_identity(raw_from: str) -> tuple[str, str]:
    text = (raw_from or "").strip()
    m = re.match(r"^(.*?)\s*<([^<>]+@[^<>]+)>$", text)
    if m:
        name = m.group(1).strip().strip('"') or "智庫管家"
        addr = m.group(2).strip()
        return name, addr
    if "@" in text:
        return "智庫管家", text
    return "智庫管家", ""


def get_email_sender_status() -> dict[str, Any]:
    """Return user-friendly status of the outbound email channel."""
    webhook_url = os.environ.get("EMAIL_WEBHOOK_URL", "").strip()
    if webhook_url:
        return {
            "configured": True,
            "provider": "gmail_bridge",
            "label": "Gmail 寄信通道已連線",
            "detail": "時間到時會自動寄信到你設定的 Gmail",
        }

    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
    email_from = os.environ.get("EMAIL_FROM", "").strip()
    _, from_addr = _parse_sender_identity(email_from)
    if brevo_key and from_addr:
        return {
            "configured": True,
            "provider": "brevo",
            "label": "雲端寄信已連線 (Brevo)",
            "detail": "時間到時會自動寄信到你設定的 Gmail",
        }

    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    if resend_key:
        return {
            "configured": True,
            "provider": "resend",
            "label": "雲端寄信已連線 (Resend)",
            "detail": "時間到時會自動寄信到你設定的 Gmail",
        }

    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pw = os.environ.get("SMTP_PASSWORD", "").strip()
    if smtp_user and smtp_pw:
        return {
            "configured": True,
            "provider": "smtp",
            "label": "Gmail SMTP 已連線",
            "detail": "時間到時會自動寄信到你設定的 Gmail",
        }

    return {
        "configured": False,
        "provider": "none",
        "label": "尚未連接寄信通道（可先預覽信件）",
        "detail": "可先存好提醒開關與時間；需設定寄信網址或金鑰才會真的寄出 Gmail",
    }


def _send_via_smtp_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    from_header: str,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_header or f"智庫管家 <{user}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)


async def send_email(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str = "",
) -> dict[str, Any]:
    """Deliver an email via the active configured provider."""
    clean_to = (to_email or "").strip()
    if "@" not in clean_to or "." not in clean_to.split("@")[-1]:
        raise EmailDeliveryError("請填入正確的 Gmail 信箱格式。")

    status = get_email_sender_status()
    provider = status["provider"]

    if provider == "gmail_bridge":
        webhook_url = os.environ.get("EMAIL_WEBHOOK_URL", "").strip()
        secret = os.environ.get("EMAIL_WEBHOOK_SECRET", "").strip()
        payload = {
            "secret": secret,
            "to": clean_to,
            "subject": subject,
            "text": text_body,
            "html": html_body or text_body,
        }
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as client:
                resp = await client.post(webhook_url, json=payload)
        except httpx.RequestError as exc:
            raise EmailDeliveryError(f"Gmail 橋接服務連線失敗：{exc}") from exc
        if resp.status_code >= 400:
            raise EmailDeliveryError(f"Gmail 橋接寄信失敗（HTTP {resp.status_code}）")
        try:
            data = resp.json()
            if isinstance(data, dict) and data.get("error"):
                raise EmailDeliveryError(f"Gmail 橋接回報錯誤：{data['error']}")
        except ValueError:
            pass
        return {"sent": True, "provider": "gmail_bridge", "to": clean_to}

    if provider == "brevo":
        brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
        sender_name, sender_addr = _parse_sender_identity(os.environ.get("EMAIL_FROM", ""))
        payload = {
            "sender": {"name": sender_name, "email": sender_addr},
            "to": [{"email": clean_to}],
            "subject": subject,
            "textContent": text_body,
            "htmlContent": html_body or f"<pre>{text_body}</pre>",
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={"api-key": brevo_key, "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.RequestError as exc:
            raise EmailDeliveryError(f"Brevo 寄信連線失敗：{exc}") from exc
        if resp.status_code >= 400:
            raise EmailDeliveryError(f"Brevo 寄信失敗（HTTP {resp.status_code}）：{resp.text[:200]}")
        return {"sent": True, "provider": "brevo", "to": clean_to}

    if provider == "resend":
        resend_key = os.environ.get("RESEND_API_KEY", "").strip()
        email_from = os.environ.get("EMAIL_FROM", "").strip() or "智庫管家 <onboarding@resend.dev>"
        payload = {
            "from": email_from,
            "to": [clean_to],
            "subject": subject,
            "text": text_body,
            "html": html_body or f"<pre>{text_body}</pre>",
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.RequestError as exc:
            raise EmailDeliveryError(f"Resend 寄信連線失敗：{exc}") from exc
        if resp.status_code >= 400:
            raise EmailDeliveryError(f"Resend 寄信失敗（HTTP {resp.status_code}）：{resp.text[:200]}")
        return {"sent": True, "provider": "resend", "to": clean_to}

    if provider == "smtp":
        host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
        port = int(os.environ.get("SMTP_PORT", "465").strip() or "465")
        user = os.environ.get("SMTP_USER", "").strip()
        password = os.environ.get("SMTP_PASSWORD", "").strip()
        email_from = os.environ.get("EMAIL_FROM", "").strip()
        try:
            await asyncio.to_thread(
                _send_via_smtp_sync,
                host,
                port,
                user,
                password,
                email_from,
                clean_to,
                subject,
                text_body,
                html_body,
            )
        except Exception as exc:
            raise EmailDeliveryError(f"SMTP 寄信失敗：{exc}") from exc
        return {"sent": True, "provider": "smtp", "to": clean_to}

    raise EmailDeliveryError("尚未連接寄信通道。")
