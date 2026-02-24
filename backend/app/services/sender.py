from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from datetime import timedelta
from email.message import EmailMessage
import base64
import html
import mimetypes
from pathlib import Path
import re
from typing import Any

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models.entities import GoogleOAuthCredential


@dataclass
class SendResult:
    ok: bool
    provider_message_id: str | None = None
    error: str | None = None
    sent_at: datetime | None = None


_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_SEPARATOR_RE = re.compile(r"^\s*[-=_]{5,}\s*$")
_BOLD_MD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_MD_RE = re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)")
_HTML_TAG_RE = re.compile(r"</?(?:b|strong|i|em)>", flags=re.IGNORECASE)


def _normalize_email_body_for_send(body: str) -> str:
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    out: list[str] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if not paragraph:
            return
        out.append(" ".join(s.strip() for s in paragraph if s.strip()))
        paragraph = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            if out and out[-1] != "":
                out.append("")
            continue
        if _SEPARATOR_RE.match(stripped) or _BULLET_RE.match(stripped):
            flush_paragraph()
            out.append(stripped)
            continue
        paragraph.append(stripped)
    flush_paragraph()
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def _body_text_to_html(body_text: str) -> str:
    escaped = html.escape(body_text)
    escaped = _BOLD_MD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC_MD_RE.sub(r"<em>\1</em>", escaped)
    escaped = escaped.replace("\n", "<br>\n")
    return (
        "<html><body>"
        "<div style=\"font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.6;"
        "color:#111827;max-width:none;white-space:normal;\">"
        f"{escaped}"
        "</div></body></html>"
    )


def _normalize_subject_for_send(subject: str) -> str:
    text = (subject or "").strip()
    if not text:
        return ""
    text = _HTML_TAG_RE.sub("", text)
    text = text.replace("**", "")
    text = re.sub(r"(?<!\*)\*(?!\*)", "", text)
    return text.strip()


def _write_outbox_eml(
    *,
    to_email: str,
    subject: str,
    body: str,
    resume_path: str | None,
    resume_filename: str | None,
    job_id: str,
) -> str:
    body_text = _normalize_email_body_for_send(body)
    msg = EmailMessage()
    msg["To"] = to_email
    msg["From"] = "demo@local"
    msg["Subject"] = _normalize_subject_for_send(subject)
    msg.set_content(body_text)
    msg.add_alternative(_body_text_to_html(body_text), subtype="html")

    if resume_path:
        path = Path(resume_path)
        if path.exists():
            # MVP: do not parse mime deeply; attach raw bytes as octet-stream
            data = path.read_bytes()
            msg.add_attachment(
                data,
                maintype="application",
                subtype="octet-stream",
                filename=(resume_filename or path.name),
            )

    out_path = Path(settings.outbox_storage_path) / f"{job_id}.eml"
    out_path.write_bytes(bytes(msg))
    return str(out_path)


def _load_gmail_credential(db: Session, user_id: str | None) -> GoogleOAuthCredential | None:
    if not user_id:
        return None
    return db.execute(
        select(GoogleOAuthCredential)
        .where(GoogleOAuthCredential.user_id == user_id, GoogleOAuthCredential.provider == "google")
        .order_by(GoogleOAuthCredential.updated_at.desc())
    ).scalars().first()


def _gmail_token_expired(cred: GoogleOAuthCredential) -> bool:
    return cred.expires_at is None or cred.expires_at <= datetime.utcnow() + timedelta(minutes=1)


def _refresh_gmail_access_token(db: Session, cred: GoogleOAuthCredential) -> None:
    if not cred.refresh_token:
        raise RuntimeError("gmail_refresh_token_missing")
    if not (settings.google_oauth_client_id and settings.google_oauth_client_secret):
        raise RuntimeError("gmail_oauth_not_configured")
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "refresh_token": cred.refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"gmail_refresh_failed:{resp.status_code}:{resp.text[:180]}")
    data = resp.json()
    cred.access_token = data.get("access_token")
    expires_in = int(data.get("expires_in") or 3600)
    cred.expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
    if data.get("scope"):
        cred.scope = data.get("scope")
    if data.get("token_type"):
        cred.token_type = data.get("token_type")
    if hasattr(cred, "updated_at"):
        cred.updated_at = datetime.utcnow()
    db.flush()


def _build_gmail_message_bytes(
    *,
    from_email: str,
    to_email: str,
    subject: str,
    body: str,
    resume_path: str | None,
    resume_filename: str | None,
) -> bytes:
    body_text = _normalize_email_body_for_send(body)
    msg = EmailMessage()
    msg["To"] = to_email
    msg["From"] = from_email
    msg["Subject"] = _normalize_subject_for_send(subject)
    msg.set_content(body_text)
    msg.add_alternative(_body_text_to_html(body_text), subtype="html")
    if resume_path:
        path = Path(resume_path)
        if path.exists():
            attachment_name = resume_filename or path.name
            mime, _ = mimetypes.guess_type(attachment_name)
            maintype, subtype = ("application", "octet-stream")
            if mime and "/" in mime:
                maintype, subtype = mime.split("/", 1)
            msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=attachment_name)
    return msg.as_bytes()


def _send_via_gmail_api(
    *,
    db: Session,
    user_id: str,
    to_email: str,
    subject: str,
    body: str,
    resume_path: str | None,
    resume_filename: str | None,
) -> SendResult:
    cred = _load_gmail_credential(db, user_id)
    if cred is None or not cred.refresh_token:
        return SendResult(ok=False, error="gmail_not_connected")
    if _gmail_token_expired(cred):
        _refresh_gmail_access_token(db, cred)
        db.flush()
    if not cred.access_token:
        return SendResult(ok=False, error="gmail_access_token_missing")

    from_email = cred.google_email or "me"
    raw_bytes = _build_gmail_message_bytes(
        from_email=from_email if from_email != "me" else "me@gmail.local",
        to_email=to_email,
        subject=subject,
        body=body,
        resume_path=resume_path,
        resume_filename=resume_filename,
    )
    raw_b64 = base64.urlsafe_b64encode(raw_bytes).decode().rstrip("=")
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    headers = {"Authorization": f"Bearer {cred.access_token}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {"raw": raw_b64}
    resp = requests.post(url, headers=headers, json=payload, timeout=45)
    if resp.status_code == 401:
        try:
            _refresh_gmail_access_token(db, cred)
            db.flush()
            headers["Authorization"] = f"Bearer {cred.access_token}"
            resp = requests.post(url, headers=headers, json=payload, timeout=45)
        except Exception as exc:  # noqa: BLE001
            return SendResult(ok=False, error=f"gmail_auth_refresh_failed:{exc}")
    if resp.status_code == 429:
        return SendResult(ok=False, error="gmail_rate_limited")
    if resp.status_code >= 400:
        return SendResult(ok=False, error=f"gmail_send_failed:{resp.status_code}:{resp.text[:200]}")
    data = resp.json() if resp.content else {}
    return SendResult(ok=True, provider_message_id=data.get("id"), sent_at=datetime.utcnow())


def send_or_create_draft(
    *,
    to_email: str,
    subject: str,
    body: str,
    resume_path: str | None,
    resume_filename: str | None = None,
    send_mode: str,
    job_id: str,
    db: Session | None = None,
    campaign_user_id: str | None = None,
) -> SendResult:
    if not to_email or to_email == "N/A":
        return SendResult(ok=False, error="missing_email")

    if send_mode == "send_scheduled" and not settings.simulate_email_send and db is not None and campaign_user_id:
        try:
            return _send_via_gmail_api(
                db=db,
                user_id=campaign_user_id,
                to_email=to_email,
                subject=subject,
                body=body,
                resume_path=resume_path,
                resume_filename=resume_filename,
            )
        except Exception as exc:  # noqa: BLE001
            return SendResult(ok=False, error=str(exc))

    try:
        out_path = _write_outbox_eml(
            to_email=to_email,
            subject=subject,
            body=body,
            resume_path=resume_path,
            resume_filename=resume_filename,
            job_id=job_id,
        )
        provider_prefix = "local-draft" if send_mode == "create_drafts_only" else "local-send"
        return SendResult(ok=True, provider_message_id=f"{provider_prefix}:{out_path}", sent_at=datetime.utcnow())
    except Exception as exc:  # noqa: BLE001
        return SendResult(ok=False, error=str(exc))
