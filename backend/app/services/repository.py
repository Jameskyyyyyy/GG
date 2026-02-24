from __future__ import annotations

from datetime import datetime
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..models.entities import User, JobContext, Contact, Campaign, CampaignContact, Resume, EmailDraft, SendJob


def touch(model_obj) -> None:
    if hasattr(model_obj, "updated_at"):
        model_obj.updated_at = datetime.utcnow()


def get_or_create_user(db: Session, email: str) -> User:
    email_norm = (email or "").strip().lower()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user:
        return user
    user = User(email=email_norm)
    db.add(user)
    db.flush()
    return user


def get_campaign_or_404(db: Session, campaign_id: str) -> Campaign | None:
    return db.execute(select(Campaign).where(Campaign.id == campaign_id)).scalar_one_or_none()


def get_job_context_or_404(db: Session, job_context_id: str) -> JobContext | None:
    return db.execute(select(JobContext).where(JobContext.id == job_context_id)).scalar_one_or_none()


def upsert_contact(db: Session, payload: dict) -> Contact:
    linkedin = payload.get("linkedin_url")
    email = payload.get("email")

    existing = None
    if linkedin:
        existing = db.execute(select(Contact).where(Contact.linkedin_url == linkedin)).scalar_one_or_none()
    if not existing and email and email != "N/A":
        existing = db.execute(select(Contact).where(Contact.email == email)).scalar_one_or_none()

    if existing:
        for field, value in payload.items():
            if value not in (None, ""):
                setattr(existing, field, value)
        touch(existing)
        db.flush()
        return existing

    contact = Contact(**payload)
    db.add(contact)
    db.flush()
    return contact


def upsert_campaign_contact(db: Session, campaign_id: str, contact_id: str, selected_bool: bool = False) -> CampaignContact:
    link = db.execute(
        select(CampaignContact).where(
            CampaignContact.campaign_id == campaign_id,
            CampaignContact.contact_id == contact_id,
        )
    ).scalar_one_or_none()
    if link:
        link.selected_bool = selected_bool if selected_bool is not None else link.selected_bool
        touch(link)
        db.flush()
        return link
    link = CampaignContact(campaign_id=campaign_id, contact_id=contact_id, selected_bool=selected_bool)
    db.add(link)
    db.flush()
    return link


def campaign_counts(db: Session, campaign_id: str) -> dict[str, int]:
    contacts_total = db.execute(select(func.count()).select_from(CampaignContact).where(CampaignContact.campaign_id == campaign_id)).scalar_one()
    contacts_selected = db.execute(select(func.count()).select_from(CampaignContact).where(CampaignContact.campaign_id == campaign_id, CampaignContact.selected_bool.is_(True))).scalar_one()
    drafts_total = db.execute(select(func.count()).select_from(EmailDraft).where(EmailDraft.campaign_id == campaign_id)).scalar_one()
    drafts_approved = db.execute(select(func.count()).select_from(EmailDraft).where(EmailDraft.campaign_id == campaign_id, EmailDraft.status == "approved")).scalar_one()
    send_jobs_total = db.execute(select(func.count()).select_from(SendJob).where(SendJob.campaign_id == campaign_id)).scalar_one()
    return {
        "contacts_total": int(contacts_total or 0),
        "contacts_selected": int(contacts_selected or 0),
        "drafts_total": int(drafts_total or 0),
        "drafts_approved": int(drafts_approved or 0),
        "send_jobs_total": int(send_jobs_total or 0),
    }


def list_campaign_contacts(db: Session, campaign_id: str) -> list[tuple[CampaignContact, Contact]]:
    rows = db.execute(
        select(CampaignContact, Contact)
        .join(Contact, CampaignContact.contact_id == Contact.id)
        .where(CampaignContact.campaign_id == campaign_id)
        .order_by(Contact.company.asc().nulls_last(), Contact.full_name.asc())
    ).all()
    return rows


def list_campaign_drafts(db: Session, campaign_id: str) -> list[EmailDraft]:
    return list(
        db.execute(
            select(EmailDraft)
            .where(EmailDraft.campaign_id == campaign_id)
            .order_by(EmailDraft.created_at.asc())
        ).scalars()
    )

