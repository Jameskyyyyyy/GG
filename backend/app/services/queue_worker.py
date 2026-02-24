from __future__ import annotations

from datetime import datetime, timedelta
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models.entities import Campaign, Contact, EmailDraft, Resume, SendJob
from .sender import send_or_create_draft
from .repository import touch

RETRY_DELAYS = [timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2)]


def process_due_send_jobs(
    db: Session,
    now: datetime | None = None,
    limit: int = 50,
    campaign_id: str | None = None,
) -> dict[str, int]:
    # `send_at` values are created from the UI's local scheduling inputs (naive local time).
    # Use local `now()` for due-job checks so fixed/random intervals are honored in local dev.
    now = now or datetime.now()
    stmt = (
        select(SendJob)
        .join(Campaign, SendJob.campaign_id == Campaign.id)
        .where(SendJob.status.in_(["queued", "retrying"]), SendJob.send_at <= now, Campaign.status != "paused")
    )
    if campaign_id:
        stmt = stmt.where(SendJob.campaign_id == campaign_id)
    jobs = list(db.execute(stmt.order_by(SendJob.send_at.asc()).limit(limit)).scalars())

    counts = {"processed": 0, "sent": 0, "failed": 0, "skipped": 0, "retrying": 0}
    last_send_ts: float | None = None

    for job in jobs:
        counts["processed"] += 1
        draft = db.execute(select(EmailDraft).where(EmailDraft.id == job.draft_id)).scalar_one_or_none()
        if not draft:
            job.status = "failed"
            job.last_error = "draft_not_found"
            touch(job)
            counts["failed"] += 1
            continue

        contact = db.execute(select(Contact).where(Contact.id == draft.contact_id)).scalar_one_or_none()
        if not contact or not contact.email or contact.email == "N/A":
            job.status = "skipped"
            job.last_error = "missing_email"
            touch(job)
            counts["skipped"] += 1
            continue

        resume_path = None
        resume_filename = None
        if draft.resume_id:
            resume = db.execute(select(Resume).where(Resume.id == draft.resume_id)).scalar_one_or_none()
            resume_path = resume.file_path if resume else None
            resume_filename = resume.file_name if resume else None

        send_mode = (job.campaign.send_mode if job.campaign else "create_drafts_only") or "create_drafts_only"
        if send_mode == "send_scheduled" and not settings.simulate_email_send:
            now_ts = time.monotonic()
            if last_send_ts is not None:
                delta = now_ts - last_send_ts
                if delta < 0.55:
                    time.sleep(0.55 - delta)

        result = send_or_create_draft(
            to_email=contact.email,
            subject=draft.subject,
            body=draft.body,
            resume_path=resume_path,
            resume_filename=resume_filename,
            send_mode=send_mode,
            job_id=job.id,
            db=db,
            campaign_user_id=(job.campaign.user_id if job.campaign else None),
        )
        if send_mode == "send_scheduled" and not settings.simulate_email_send:
            last_send_ts = time.monotonic()
        job.attempts += 1

        if result.ok:
            job.status = "sent"
            job.provider_message_id = result.provider_message_id
            job.sent_at = result.sent_at or datetime.utcnow()
            job.last_error = None
            touch(job)
            counts["sent"] += 1
        else:
            err = result.error or "send_failed"
            if err == "missing_email":
                job.status = "skipped"
                job.last_error = err
                counts["skipped"] += 1
            else:
                if err.startswith("gmail_not_connected") or err.startswith("gmail_refresh_failed") or err.startswith("gmail_auth_refresh_failed"):
                    if job.campaign:
                        job.campaign.status = "paused"
                        touch(job.campaign)
                if job.attempts <= len(RETRY_DELAYS):
                    job.status = "retrying"
                    job.last_error = err
                    job.send_at = now + RETRY_DELAYS[job.attempts - 1]
                    counts["retrying"] += 1
                else:
                    job.status = "failed"
                    job.last_error = err
                    counts["failed"] += 1
            touch(job)

    return counts
