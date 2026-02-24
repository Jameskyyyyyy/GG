from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import hmac
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models.entities import Campaign, CampaignContact, Contact, EmailDraft, GoogleOAuthCredential, JobContext, Resume, SendJob, User
from ..schemas.api import (
    ApproveDraftsIn,
    ApproveDraftsResponse,
    CampaignCreate,
    CampaignSetupUpdateIn,
    CampaignDashboardResponse,
    CampaignDetailResponse,
    CampaignLogsResponse,
    CampaignRenameIn,
    CampaignSummary,
    ContactOut,
    ContactUpdateIn,
    DraftGenerateIn,
    DraftGenerateResponse,
    DraftUpdateIn,
    EmailDraftOut,
    FiltersIn,
    GenerateContactsResponse,
    JobContextCreate,
    JobContextOut,
    ResumeUploadResponse,
    ScheduleSendIn,
    ScheduleSendResponse,
    SelectContactsIn,
    SelectContactsResponse,
    SendJobOut,
    StatusResponse,
    UserEmailIn,
)
from ..services.contact_generation import JobContextLike, generate_contacts
from ..services.domains import COMPANY_DOMAINS
from ..services.drafting import generate_draft
from ..services.jd_keywords import extract_keywords_from_jd
from ..services.queue_worker import process_due_send_jobs
from ..services.sender import send_or_create_draft
from ..services.repository import (
    campaign_counts,
    get_campaign_or_404,
    get_job_context_or_404,
    get_or_create_user,
    list_campaign_contacts,
    list_campaign_drafts,
    touch,
    upsert_campaign_contact,
    upsert_contact,
)
from ..services.scheduling import schedule_send_times
from ..utils.common import sha256_bytes

router = APIRouter()
logger = logging.getLogger(__name__)


def _normalize_contact_identity_name(value: str | None) -> str:
    import re
    text = (value or "").strip().lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_company_identity(value: str | None) -> str:
    import re
    text = (value or "").strip().lower()
    text = re.sub(r"[^a-z0-9\s&]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


@router.get("/metadata/autocomplete")
def metadata_autocomplete() -> dict[str, Any]:
    companies = sorted(COMPANY_DOMAINS.keys(), key=lambda x: x.lower())
    return {"companies": companies}


def _historically_sent_contact_identities_for_user(db: Session, user_id: str) -> tuple[set[str], set[tuple[str, str]]]:
    rows = db.execute(
        select(Contact)
        .join(EmailDraft, EmailDraft.contact_id == Contact.id)
        .join(SendJob, SendJob.draft_id == EmailDraft.id)
        .join(Campaign, Campaign.id == EmailDraft.campaign_id)
        .where(Campaign.user_id == user_id, SendJob.status == "sent")
    ).scalars().all()

    sent_emails: set[str] = set()
    sent_name_company: set[tuple[str, str]] = set()
    for c in rows:
        if c.email:
            sent_emails.add(c.email.strip().lower())
        name_key = _normalize_contact_identity_name(c.full_name or f"{c.first_name or ''} {c.last_name or ''}")
        company_key = _normalize_company_identity(c.company)
        if name_key:
            sent_name_company.add((name_key, company_key))
    return sent_emails, sent_name_company


def _ensure_campaign(db: Session, campaign_id: str) -> Campaign:
    campaign = get_campaign_or_404(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def _ensure_draft(db: Session, draft_id: str) -> EmailDraft:
    draft = db.execute(select(EmailDraft).where(EmailDraft.id == draft_id)).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


def _google_oauth_configured() -> bool:
    return bool(settings.google_oauth_client_id and settings.google_oauth_client_secret and settings.google_oauth_redirect_uri)


def _get_google_credential(db: Session, user_id: str) -> GoogleOAuthCredential | None:
    return db.execute(
        select(GoogleOAuthCredential)
        .where(GoogleOAuthCredential.user_id == user_id, GoogleOAuthCredential.provider == "google")
        .order_by(GoogleOAuthCredential.updated_at.desc())
    ).scalars().first()


def _sign_google_state(user_email: str, issued_at: datetime | None = None) -> str:
    ts = int((issued_at or datetime.utcnow()).timestamp())
    payload = f"{(user_email or '').strip().lower()}|{ts}"
    sig = hmac.new(settings.google_oauth_state_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def _verify_google_state(state: str, max_age_minutes: int = 20) -> str:
    parts = (state or "").split("|")
    if len(parts) != 3:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    email, ts_str, sig = parts
    payload = f"{email}|{ts_str}"
    expected = hmac.new(settings.google_oauth_state_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=400, detail="Invalid OAuth state signature")
    try:
        ts = int(ts_str)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state timestamp") from exc
    if datetime.utcnow() - datetime.utcfromtimestamp(ts) > timedelta(minutes=max_age_minutes):
        raise HTTPException(status_code=400, detail="OAuth state expired")
    return email.strip().lower()


def _serialize_job_context(jc: JobContext) -> JobContextOut:
    return JobContextOut(
        id=jc.id,
        user_id=jc.user_id,
        job_name=jc.job_name,
        company=jc.company,
        city=jc.city,
        jd_text=jc.jd_text,
        extracted_keywords=jc.extracted_keywords,
        created_at=jc.created_at,
    )


def _serialize_campaign(c: Campaign) -> CampaignSummary:
    return CampaignSummary(
        id=c.id,
        user_id=c.user_id,
        job_context_id=c.job_context_id,
        status=c.status,
        send_mode=c.send_mode,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _serialize_contact(contact: Contact, selected_bool: bool | None = None) -> ContactOut:
    raw_data = contact.raw_data or {}
    return ContactOut(
        id=contact.id,
        full_name=contact.full_name,
        first_name=contact.first_name,
        last_name=contact.last_name,
        title=contact.title,
        company=contact.company,
        city=contact.city,
        school=contact.school,
        linkedin_url=contact.linkedin_url,
        email=contact.email,
        source_tag=contact.source_tag,
        raw_data=raw_data,
        fit_score=raw_data.get("fit_score"),
        fit_reasons=raw_data.get("fit_reasons") or [],
        selected_bool=selected_bool,
    )


def _serialize_draft(d: EmailDraft) -> EmailDraftOut:
    return EmailDraftOut(
        id=d.id,
        campaign_id=d.campaign_id,
        contact_id=d.contact_id,
        resume_id=d.resume_id,
        subject=d.subject,
        body=d.body,
        common_ground=(d.common_ground or []),
        status=d.status,
        template_id=d.template_id,
        tone=d.tone,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _serialize_send_job(j: SendJob) -> SendJobOut:
    return SendJobOut(
        id=j.id,
        campaign_id=j.campaign_id,
        draft_id=j.draft_id,
        send_at=j.send_at,
        status=j.status,
        provider_message_id=j.provider_message_id,
        attempts=j.attempts,
        last_error=j.last_error,
        sent_at=j.sent_at,
        created_at=j.created_at,
        updated_at=j.updated_at,
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/auth/google/status")
def google_auth_status(user_email: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return {"configured": _google_oauth_configured(), "connected": False, "email": None}
    cred = _get_google_credential(db, user.id)
    return {
        "configured": _google_oauth_configured(),
        "connected": cred is not None and bool(cred.refresh_token),
        "email": (cred.google_email if cred else None),
        "connected_at": (cred.updated_at.isoformat() if cred and cred.updated_at else None),
        "expires_at": (cred.expires_at.isoformat() if cred and cred.expires_at else None),
    }


@router.get("/auth/google/start")
def google_auth_start(user_email: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    get_or_create_user(db, email_norm)
    db.commit()
    if not _google_oauth_configured():
        return {"configured": False, "auth_url": None}

    state_token = _sign_google_state(email_norm)
    query = urlencode(
        {
            "client_id": settings.google_oauth_client_id,
            "redirect_uri": settings.google_oauth_redirect_uri,
            "response_type": "code",
            "scope": settings.google_oauth_scope,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state_token,
        }
    )
    return {
        "configured": True,
        "auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?{query}",
    }


@router.get("/auth/google/callback", response_model=None)
def google_auth_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: Session = Depends(get_db)):
    if error:
        return HTMLResponse(f"<html><body><h3>Google OAuth failed</h3><p>{error}</p></body></html>", status_code=400)
    if not code:
        return HTMLResponse("<html><body><h3>Missing authorization code</h3></body></html>", status_code=400)
    if not state:
        return HTMLResponse("<html><body><h3>Missing OAuth state</h3></body></html>", status_code=400)
    if not _google_oauth_configured():
        return HTMLResponse("<html><body><h3>Google OAuth not configured on server.</h3></body></html>", status_code=503)

    email_norm = _verify_google_state(state)
    user = get_or_create_user(db, email_norm)

    token_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "redirect_uri": settings.google_oauth_redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if token_resp.status_code >= 400:
        logger.error("Google token exchange failed: %s", token_resp.text)
        return HTMLResponse("<html><body><h3>Token exchange failed.</h3><p>Check server logs.</p></body></html>", status_code=502)
    token_json = token_resp.json()

    gmail_profile_email = None
    access_token = token_json.get("access_token")
    if access_token:
        try:
            profile_resp = requests.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/profile",
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=20,
            )
            if profile_resp.ok:
                gmail_profile_email = (profile_resp.json() or {}).get("emailAddress")
        except Exception:  # noqa: BLE001
            logger.exception("Failed to fetch Gmail profile after OAuth callback")

    cred = _get_google_credential(db, user.id)
    if cred is None:
        cred = GoogleOAuthCredential(user_id=user.id, provider="google")
        db.add(cred)
        db.flush()

    expires_in = int(token_json.get("expires_in") or 3600)
    cred.google_email = gmail_profile_email
    cred.access_token = token_json.get("access_token")
    if token_json.get("refresh_token"):
        cred.refresh_token = token_json.get("refresh_token")
    cred.token_type = token_json.get("token_type")
    cred.scope = token_json.get("scope")
    cred.expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
    touch(cred)
    db.commit()

    return HTMLResponse(
        "<html><body><h3>Gmail connected successfully.</h3><p>You can return to the app and click Refresh Status.</p></body></html>"
    )


@router.post("/auth/google/disconnect")
def google_auth_disconnect(payload: UserEmailIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    email_norm = (payload.user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return {"ok": True, "disconnected": False}
    cred = _get_google_credential(db, user.id)
    if cred:
        db.delete(cred)
        db.commit()
        return {"ok": True, "disconnected": True}
    return {"ok": True, "disconnected": False}


@router.post("/job_contexts", response_model=JobContextOut)
def create_job_context(payload: JobContextCreate, db: Session = Depends(get_db)):
    user = get_or_create_user(db, payload.user_email)
    extracted_keywords = extract_keywords_from_jd(payload.jd_text)
    jc = JobContext(
        user_id=user.id,
        job_name=payload.job_name.strip(),
        company=payload.company.strip(),
        city=(payload.city.strip() if payload.city else None),
        jd_text=payload.jd_text,
        extracted_keywords=extracted_keywords,
    )
    db.add(jc)
    db.commit()
    db.refresh(jc)
    return _serialize_job_context(jc)


@router.post("/campaigns", response_model=CampaignSummary)
def create_campaign(payload: CampaignCreate, db: Session = Depends(get_db)):
    user = get_or_create_user(db, payload.user_email)
    jc = get_job_context_or_404(db, payload.job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")
    if jc.user_id != user.id:
        raise HTTPException(status_code=400, detail="job_context does not belong to user")

    campaign = Campaign(user_id=user.id, job_context_id=jc.id, status="draft")
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return _serialize_campaign(campaign)


@router.patch("/campaigns/{campaign_id}/setup")
def update_campaign_setup(campaign_id: str, payload: CampaignSetupUpdateIn, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    jc = get_job_context_or_404(db, campaign.job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")

    campaign_name = (payload.campaign_name or "").strip()
    primary_company = (payload.primary_company or "").strip()
    if not campaign_name:
        raise HTTPException(status_code=422, detail={"error": True, "message": "campaign_name is required", "code": "INVALID_SETUP"})
    if not primary_company:
        raise HTTPException(status_code=422, detail={"error": True, "message": "primary_company is required", "code": "INVALID_SETUP"})

    jc.job_name = campaign_name
    jc.company = primary_company
    jc.city = (payload.primary_city or "").strip() or None
    jc.jd_text = payload.jd_text
    jc.extracted_keywords = extract_keywords_from_jd(payload.jd_text)

    existing_meta = dict(campaign.metadata_json or {})
    existing_meta["setup"] = {
        "companies": payload.companies,
        "cities": payload.cities,
        "schools": payload.schools,
        "hr_keywords": payload.hr_keywords,
        "front_office_keywords": payload.front_office_keywords,
        "custom_keywords": payload.custom_keywords,
        "seniority_levels": payload.seniority_levels,
        "max_per_company": payload.max_per_company,
    }
    campaign.metadata_json = existing_meta
    if campaign.status in {"completed", "cancelled"}:
        campaign.status = "drafting"
    touch(campaign)
    db.commit()
    return {
        "ok": True,
        "campaign": _serialize_campaign(campaign).model_dump(),
        "job_context": _serialize_job_context(jc).model_dump(),
    }


@router.patch("/campaigns/{campaign_id}/rename")
def rename_campaign(campaign_id: str, payload: CampaignRenameIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    campaign = _ensure_campaign(db, campaign_id)
    jc = get_job_context_or_404(db, campaign.job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail={"error": True, "message": "name is required", "code": "INVALID_NAME"})
    jc.job_name = name
    touch(campaign)
    db.commit()
    return {
        "ok": True,
        "campaign": _serialize_campaign(campaign).model_dump(),
        "job_context": _serialize_job_context(jc).model_dump(),
    }


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(campaign_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    campaign = _ensure_campaign(db, campaign_id)
    job_context_id = campaign.job_context_id
    user_id = campaign.user_id
    db.delete(campaign)
    db.flush()

    remaining = db.execute(
        select(Campaign).where(Campaign.job_context_id == job_context_id, Campaign.user_id == user_id)
    ).scalars().first()
    if remaining is None:
        orphan_jc = db.execute(select(JobContext).where(JobContext.id == job_context_id)).scalar_one_or_none()
        if orphan_jc is not None:
            db.delete(orphan_jc)

    db.commit()
    return {"ok": True, "deleted_campaign_id": campaign_id}


@router.get("/campaigns/{campaign_id}", response_model=CampaignDetailResponse)
def get_campaign(campaign_id: str, include_lists: bool = True, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    jc = get_job_context_or_404(db, campaign.job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")

    counts = campaign_counts(db, campaign_id)
    contacts_rows = list_campaign_contacts(db, campaign_id) if include_lists else []
    drafts = list_campaign_drafts(db, campaign_id) if include_lists else []

    return CampaignDetailResponse(
        campaign=_serialize_campaign(campaign),
        job_context=_serialize_job_context(jc),
        contacts_total=counts["contacts_total"],
        contacts_selected=counts["contacts_selected"],
        drafts_total=counts["drafts_total"],
        drafts_approved=counts["drafts_approved"],
        send_jobs_total=counts["send_jobs_total"],
        drafts=[_serialize_draft(d) for d in drafts],
        contacts=[_serialize_contact(contact, selected_bool=link.selected_bool) for link, contact in contacts_rows],
    )


@router.get("/campaigns")
def list_campaigns(user_email: str, db: Session = Depends(get_db)):
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return {"campaigns": []}

    campaigns = list(
        db.execute(
            select(Campaign, JobContext)
            .join(JobContext, Campaign.job_context_id == JobContext.id)
            .where(Campaign.user_id == user.id)
            .order_by(Campaign.created_at.desc())
        ).all()
    )
    rows: list[dict[str, Any]] = []
    for campaign, jc in campaigns:
        counts = campaign_counts(db, campaign.id)
        send_jobs = list(
            db.execute(select(SendJob).where(SendJob.campaign_id == campaign.id)).scalars()
        )
        status_counts = Counter(job.status for job in send_jobs)
        fit_scores: list[int] = []
        for _, contact in list_campaign_contacts(db, campaign.id):
            raw = contact.raw_data or {}
            fs = raw.get("fit_score")
            if isinstance(fs, (int, float)):
                fit_scores.append(int(fs))
        rows.append(
            {
                "campaign": _serialize_campaign(campaign).model_dump(),
                "job_context": _serialize_job_context(jc).model_dump(),
                "counts": {
                    **counts,
                    "queued": int(status_counts.get("queued", 0) + status_counts.get("retrying", 0)),
                    "sent": int(status_counts.get("sent", 0)),
                    "failed_or_skipped": int(status_counts.get("failed", 0) + status_counts.get("skipped", 0)),
                    "avg_fit_score": round(sum(fit_scores) / len(fit_scores), 1) if fit_scores else 0,
                    "opens": 0,
                    "clicks": 0,
                    "open_rate": 0,
                    "click_rate": 0,
                },
            }
        )
    return {"campaigns": rows}


@router.get("/campaigns/{campaign_id}/contacts", response_model=list[ContactOut])
def list_contacts_for_campaign(campaign_id: str, db: Session = Depends(get_db)):
    _ensure_campaign(db, campaign_id)
    rows = list_campaign_contacts(db, campaign_id)
    return [_serialize_contact(contact, selected_bool=link.selected_bool) for link, contact in rows]


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(contact_id: str, payload: ContactUpdateIn, db: Session = Depends(get_db)):
    contact = db.execute(select(Contact).where(Contact.id == contact_id)).scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")

    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        return _serialize_contact(contact)

    editable_fields = {"first_name", "last_name", "full_name", "title", "company", "city", "linkedin_url", "email"}
    for key, value in fields.items():
        if key not in editable_fields:
            continue
        cleaned = value.strip() if isinstance(value, str) else value
        setattr(contact, key, cleaned or None)

    if not (contact.full_name or "").strip():
        recomposed = " ".join(part for part in [contact.first_name or "", contact.last_name or ""] if part).strip()
        contact.full_name = recomposed or "Unknown"

    raw = dict(contact.raw_data or {})
    raw.update(
        {
            "first_name": contact.first_name,
            "last_name": contact.last_name,
            "full_name": contact.full_name,
            "title": contact.title,
            "company": contact.company,
            "city": contact.city,
            "linkedin_url": contact.linkedin_url,
            "email": contact.email,
        }
    )
    contact.raw_data = raw
    touch(contact)
    db.commit()
    db.refresh(contact)
    return _serialize_contact(contact)


@router.post("/campaigns/{campaign_id}/duplicate")
def duplicate_campaign(campaign_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    source_campaign = _ensure_campaign(db, campaign_id)
    source_jc = get_job_context_or_404(db, source_campaign.job_context_id)
    if source_jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")

    new_jc = JobContext(
        user_id=source_jc.user_id,
        job_name=source_jc.job_name,
        company=source_jc.company,
        city=source_jc.city,
        jd_text=source_jc.jd_text,
        extracted_keywords=deepcopy(source_jc.extracted_keywords),
    )
    db.add(new_jc)
    db.flush()

    cloned_metadata = deepcopy(source_campaign.metadata_json) if source_campaign.metadata_json else None
    if isinstance(cloned_metadata, dict):
        cloned_metadata.pop("scheduled_at", None)

    new_campaign = Campaign(
        user_id=source_campaign.user_id,
        job_context_id=new_jc.id,
        status="draft",
        send_mode=None,
        metadata_json=cloned_metadata,
    )
    db.add(new_campaign)
    db.flush()

    source_links = list(
        db.execute(select(CampaignContact).where(CampaignContact.campaign_id == source_campaign.id)).scalars()
    )
    for link in source_links:
        db.add(
            CampaignContact(
                campaign_id=new_campaign.id,
                contact_id=link.contact_id,
                selected_bool=bool(link.selected_bool),
            )
        )

    source_drafts = list(
        db.execute(select(EmailDraft).where(EmailDraft.campaign_id == source_campaign.id)).scalars()
    )
    for draft in source_drafts:
        db.add(
            EmailDraft(
                campaign_id=new_campaign.id,
                contact_id=draft.contact_id,
                resume_id=draft.resume_id,
                subject=draft.subject,
                body=draft.body,
                common_ground=deepcopy(draft.common_ground),
                status=draft.status if draft.status in {"generated", "edited", "approved"} else "generated",
                template_id=draft.template_id,
                tone=draft.tone,
            )
        )

    db.commit()
    db.refresh(new_campaign)
    db.refresh(new_jc)
    return {
        "ok": True,
        "campaign": _serialize_campaign(new_campaign).model_dump(),
        "job_context": _serialize_job_context(new_jc).model_dump(),
        "setup": (cloned_metadata or {}).get("setup"),
    }


@router.post("/campaigns/{campaign_id}/generate_contacts", response_model=GenerateContactsResponse)
def generate_campaign_contacts(campaign_id: str, filters: FiltersIn, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    jc = get_job_context_or_404(db, campaign.job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")

    try:
        filter_payload = filters.model_dump() if hasattr(filters, "model_dump") else filters.dict()
        result = generate_contacts(
            filters=filter_payload,
            job_context=JobContextLike(
                job_name=jc.job_name,
                company=jc.company,
                city=jc.city,
                jd_text=jc.jd_text,
                extracted_keywords=jc.extracted_keywords,
            ),
            serpapi_key=settings.serpapi_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Contact generation failed: {exc}") from exc

    if bool(filter_payload.get("avoid_previously_emailed_contacts")):
        sent_emails, sent_name_company = _historically_sent_contact_identities_for_user(db, campaign.user_id)
        filtered_rows: list[dict[str, Any]] = []
        for row in result.rows:
            email_key = ((row.get("email") or "").strip().lower())
            name_key = _normalize_contact_identity_name(row.get("full_name") or f"{row.get('first_name') or ''} {row.get('last_name') or ''}")
            company_key = _normalize_company_identity(row.get("company"))
            if email_key and email_key != "n/a" and email_key in sent_emails:
                continue
            if name_key and (name_key, company_key) in sent_name_company:
                continue
            filtered_rows.append(row)
        result.rows = filtered_rows

    if bool(filter_payload.get("replace_existing_contacts")):
        db.execute(delete(SendJob).where(SendJob.campaign_id == campaign.id))
        db.execute(delete(EmailDraft).where(EmailDraft.campaign_id == campaign.id))
        db.execute(delete(CampaignContact).where(CampaignContact.campaign_id == campaign.id))
        db.flush()

    stored_contacts: list[Contact] = []
    for row in result.rows:
        payload = {
            "full_name": row.get("full_name") or "Unknown",
            "first_name": row.get("first_name"),
            "last_name": row.get("last_name"),
            "title": row.get("title"),
            "company": row.get("company"),
            "city": row.get("city"),
            "school": row.get("school"),
            "linkedin_url": row.get("linkedin_url"),
            "email": row.get("email"),
            "source_tag": row.get("source_tag"),
            "raw_data": row.get("raw_data"),
        }
        contact = upsert_contact(db, payload)
        upsert_campaign_contact(db, campaign_id=campaign.id, contact_id=contact.id, selected_bool=False)
        stored_contacts.append(contact)

    campaign.status = "drafting"
    touch(campaign)
    db.commit()

    return GenerateContactsResponse(
        campaign_id=campaign.id,
        total_generated=len(stored_contacts),
        contacts=[_serialize_contact(c, selected_bool=False) for c in stored_contacts],
    )


@router.post("/campaigns/{campaign_id}/select_contacts", response_model=SelectContactsResponse)
def select_campaign_contacts(campaign_id: str, payload: SelectContactsIn, db: Session = Depends(get_db)):
    _ensure_campaign(db, campaign_id)
    for cid in payload.contact_ids:
        upsert_campaign_contact(db, campaign_id=campaign_id, contact_id=cid, selected_bool=payload.selected)
    db.commit()

    selected_count = db.execute(
        select(CampaignContact).where(CampaignContact.campaign_id == campaign_id, CampaignContact.selected_bool.is_(True))
    ).scalars().all()
    return SelectContactsResponse(campaign_id=campaign_id, selected_count=len(selected_count))


@router.post("/resumes/upload", response_model=ResumeUploadResponse)
def upload_resume(
    user_email: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    user = get_or_create_user(db, user_email)
    file_bytes = file.file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file")
    file_hash = sha256_bytes(file_bytes)
    suffix = Path(file.filename or "resume.bin").suffix or ".bin"
    file_name = file.filename or f"resume{suffix}"
    stored_path = Path(settings.resume_storage_path) / f"{file_hash}{suffix}"
    stored_path.write_bytes(file_bytes)

    resume = Resume(user_id=user.id, file_path=str(stored_path), file_name=file_name, file_hash=file_hash)
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return ResumeUploadResponse(id=resume.id, file_name=resume.file_name, file_path=resume.file_path, file_hash=resume.file_hash, created_at=resume.created_at)


@router.get("/resumes/latest")
def latest_resume(user_email: str, db: Session = Depends(get_db)):
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return None
    resume = db.execute(
        select(Resume)
        .where(Resume.user_id == user.id)
        .order_by(Resume.created_at.desc())
    ).scalars().first()
    if resume is None:
        return None
    return ResumeUploadResponse(
        id=resume.id,
        file_name=resume.file_name,
        file_path=resume.file_path,
        file_hash=resume.file_hash,
        created_at=resume.created_at,
    )


@router.post("/campaigns/{campaign_id}/drafts/generate", response_model=DraftGenerateResponse)
def generate_campaign_drafts(campaign_id: str, payload: DraftGenerateIn, db: Session = Depends(get_db)):
    try:
        campaign = _ensure_campaign(db, campaign_id)
        jc = get_job_context_or_404(db, campaign.job_context_id)
        if jc is None:
            raise HTTPException(status_code=404, detail="Job context not found")

        if payload.resume_id:
            resume = db.execute(select(Resume).where(Resume.id == payload.resume_id)).scalar_one_or_none()
            if resume is None:
                raise HTTPException(
                    status_code=422,
                    detail={"error": True, "message": "Resume not found. Upload resume first.", "code": "RESUME_NOT_FOUND"},
                )
            if resume.user_id != campaign.user_id:
                raise HTTPException(
                    status_code=422,
                    detail={"error": True, "message": "Resume does not belong to this user", "code": "RESUME_USER_MISMATCH"},
                )
        if not payload.template_id:
            raise HTTPException(
                status_code=422,
                detail={"error": True, "message": "template_id is required", "code": "INVALID_DRAFT_REQUEST"},
            )

        selected_links = db.execute(
            select(CampaignContact, Contact)
            .join(Contact, CampaignContact.contact_id == Contact.id)
            .where(CampaignContact.campaign_id == campaign_id, CampaignContact.selected_bool.is_(True))
        ).all()
        if not selected_links:
            raise HTTPException(status_code=400, detail="No selected contacts in campaign")

        drafts_out: list[EmailDraft] = []
        # Batch contacts in groups of 5 to avoid long-running generation spikes if LLM-backed generation is enabled later.
        for batch_start in range(0, len(selected_links), 5):
            batch = selected_links[batch_start : batch_start + 5]
            for _, contact in batch:
                draft_payload = generate_draft(
                    contact=contact,
                    job_context=jc,
                    template_id=payload.template_id,
                    tone=payload.tone,
                    user_profile_text=payload.user_profile_text,
                    use_common_ground=payload.use_common_ground,
                    sender_name="Your Name",
                    custom_template_subject=payload.custom_template_subject,
                    custom_template_body=payload.custom_template_body,
                )

                existing = db.execute(
                    select(EmailDraft).where(EmailDraft.campaign_id == campaign_id, EmailDraft.contact_id == contact.id)
                ).scalar_one_or_none()
                if existing:
                    existing.subject = draft_payload["subject"]
                    existing.body = draft_payload["body"]
                    existing.common_ground = draft_payload["common_ground"]
                    existing.template_id = draft_payload["template_id"]
                    existing.tone = draft_payload["tone"]
                    existing.resume_id = payload.resume_id
                    if existing.status != "approved":
                        existing.status = "generated"
                    touch(existing)
                    draft = existing
                else:
                    draft = EmailDraft(
                        campaign_id=campaign_id,
                        contact_id=contact.id,
                        resume_id=payload.resume_id,
                        subject=draft_payload["subject"],
                        body=draft_payload["body"],
                        common_ground=draft_payload["common_ground"],
                        status="generated",
                        template_id=draft_payload["template_id"],
                        tone=draft_payload["tone"],
                    )
                    db.add(draft)
                    db.flush()
                drafts_out.append(draft)
            db.flush()

        campaign.status = "drafting"
        touch(campaign)
        db.commit()
        for d in drafts_out:
            db.refresh(d)
        return DraftGenerateResponse(campaign_id=campaign_id, created_count=len(drafts_out), drafts=[_serialize_draft(d) for d in drafts_out])
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Draft generation failed for campaign_id=%s", campaign_id)
        db.rollback()
        return JSONResponse(
            status_code=422,
            content={"error": True, "message": f"Draft generation failed: {exc}", "code": "DRAFT_GENERATION_FAILED"},
        )


@router.get("/campaigns/{campaign_id}/drafts", response_model=list[EmailDraftOut])
def list_drafts_for_campaign(campaign_id: str, db: Session = Depends(get_db)):
    _ensure_campaign(db, campaign_id)
    drafts = list_campaign_drafts(db, campaign_id)
    return [_serialize_draft(d) for d in drafts]


@router.patch("/drafts/{draft_id}", response_model=EmailDraftOut)
def update_draft(draft_id: str, payload: DraftUpdateIn, db: Session = Depends(get_db)):
    draft = _ensure_draft(db, draft_id)
    if payload.subject is not None:
        draft.subject = payload.subject
    if payload.body is not None:
        draft.body = payload.body
    if draft.status == "generated":
        draft.status = "edited"
    touch(draft)
    db.commit()
    db.refresh(draft)
    return _serialize_draft(draft)


@router.post("/drafts/{draft_id}/send_test")
def send_test_draft_email(draft_id: str, payload: UserEmailIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    draft = _ensure_draft(db, draft_id)
    campaign = _ensure_campaign(db, draft.campaign_id)
    user_email = (payload.user_email or "").strip().lower()
    if not user_email:
        raise HTTPException(status_code=422, detail={"error": True, "message": "user_email is required", "code": "INVALID_TEST_EMAIL"})

    resume_path = None
    resume_filename = None
    if draft.resume_id:
        resume = db.execute(select(Resume).where(Resume.id == draft.resume_id)).scalar_one_or_none()
        if resume:
            resume_path = resume.file_path
            resume_filename = resume.file_name

    subject = f"[Test Email] {draft.subject or ''}".strip()
    result = send_or_create_draft(
        to_email=user_email,
        subject=subject,
        body=draft.body or "",
        resume_path=resume_path,
        resume_filename=resume_filename,
        send_mode="send_scheduled",
        job_id=f"test-{draft.id}",
        db=db,
        campaign_user_id=campaign.user_id,
    )
    if not result.ok:
        code = "TEST_EMAIL_SEND_FAILED"
        status_code = 503
        if (result.error or "").startswith("gmail_not_connected"):
            status_code = 422
            code = "GMAIL_NOT_CONNECTED"
        raise HTTPException(status_code=status_code, detail={"error": True, "message": result.error or "send_failed", "code": code})
    return {
        "ok": True,
        "draft_id": draft.id,
        "to_email": user_email,
        "subject": subject,
        "provider_message_id": result.provider_message_id,
        "sent_at": result.sent_at.isoformat() if result.sent_at else None,
    }


@router.post("/drafts/approve", response_model=ApproveDraftsResponse)
def approve_drafts(payload: ApproveDraftsIn, db: Session = Depends(get_db)):
    if not payload.approve_all and not payload.draft_ids:
        raise HTTPException(status_code=400, detail="Provide draft_ids or set approve_all=true")

    if payload.approve_all:
        drafts = list(db.execute(select(EmailDraft)).scalars())
    else:
        drafts = list(db.execute(select(EmailDraft).where(EmailDraft.id.in_(payload.draft_ids or []))).scalars())

    for draft in drafts:
        draft.status = "approved"
        touch(draft)
    db.commit()
    return ApproveDraftsResponse(approved_count=len(drafts))


@router.post("/campaigns/{campaign_id}/schedule_send", response_model=ScheduleSendResponse)
def schedule_send(campaign_id: str, payload: ScheduleSendIn, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    approved_drafts = list(
        db.execute(select(EmailDraft).where(EmailDraft.campaign_id == campaign_id, EmailDraft.status == "approved")).scalars()
    )
    if not approved_drafts:
        raise HTTPException(status_code=400, detail="No approved drafts to schedule")

    windows = [w.model_dump() if hasattr(w, "model_dump") else w.dict() for w in (payload.windows or [])] or None
    schedule_times = schedule_send_times(
        count=len(approved_drafts),
        start_datetime=payload.start_datetime,
        windows=windows,
        daily_cap=payload.daily_cap,
        hourly_cap=payload.hourly_cap,
        random_delay_min_seconds=payload.random_delay_min_seconds,
        random_delay_max_seconds=payload.random_delay_max_seconds,
    )

    created = 0
    draft_by_id = {d.id: d for d in approved_drafts}
    for draft, send_at in zip(approved_drafts, schedule_times):
        existing_open = db.execute(
            select(SendJob).where(SendJob.draft_id == draft.id, SendJob.status.in_(["queued", "retrying", "sent"]))
        ).scalar_one_or_none()
        if existing_open:
            if existing_open.status == "sent":
                # Do not recreate a send job for drafts already sent.
                continue
            # Re-schedule existing queued/retrying job for this draft (supports re-running "Send now" or re-scheduling).
            existing_open.send_at = send_at
            existing_open.status = "queued"
            existing_open.last_error = None
            existing_open.sent_at = None
            existing_open.provider_message_id = None
            existing_open.attempts = 0
            touch(existing_open)
            created += 1
            continue
        send_job = SendJob(campaign_id=campaign_id, draft_id=draft.id, send_at=send_at, status="queued")
        db.add(send_job)
        created += 1

    campaign.status = "scheduled"
    campaign.send_mode = payload.send_mode
    campaign.metadata_json = {
        "sending_account": payload.sending_account,
        "daily_cap": payload.daily_cap,
        "hourly_cap": payload.hourly_cap,
        "random_delay_range": [payload.random_delay_min_seconds, payload.random_delay_max_seconds],
        "windows": windows,
        "scheduled_at": datetime.utcnow().isoformat(),
    }
    touch(campaign)
    db.commit()

    return ScheduleSendResponse(campaign_id=campaign_id, send_jobs_created=created, status=campaign.status)


@router.post("/campaigns/{campaign_id}/pause", response_model=StatusResponse)
def pause_campaign(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    campaign.status = "paused"
    touch(campaign)
    db.commit()
    return StatusResponse(campaign_id=campaign_id, status=campaign.status)


@router.post("/campaigns/{campaign_id}/resume", response_model=StatusResponse)
def resume_campaign(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    campaign.status = "scheduled"
    touch(campaign)
    db.commit()
    return StatusResponse(campaign_id=campaign_id, status=campaign.status)


@router.post("/campaigns/{campaign_id}/cancel", response_model=StatusResponse)
def cancel_campaign(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    campaign.status = "cancelled"
    touch(campaign)
    queued_jobs = list(
        db.execute(select(SendJob).where(SendJob.campaign_id == campaign_id, SendJob.status.in_(["queued", "retrying"]))).scalars()
    )
    for job in queued_jobs:
        job.status = "cancelled"
        touch(job)
    db.commit()
    return StatusResponse(campaign_id=campaign_id, status=campaign.status)


@router.get("/campaigns/{campaign_id}/logs", response_model=CampaignLogsResponse)
def campaign_logs(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    jobs = list(
        db.execute(select(SendJob).where(SendJob.campaign_id == campaign_id).order_by(SendJob.send_at.asc())).scalars()
    )
    counts = Counter(job.status for job in jobs)
    return CampaignLogsResponse(
        campaign_id=campaign_id,
        campaign_status=campaign.status,
        counts=dict(counts),
        send_jobs=[_serialize_send_job(j) for j in jobs],
    )


@router.get("/campaigns/{campaign_id}/dashboard", response_model=CampaignDashboardResponse)
def campaign_dashboard(campaign_id: str, db: Session = Depends(get_db)):
    campaign = _ensure_campaign(db, campaign_id)
    jobs = list(
        db.execute(select(SendJob).where(SendJob.campaign_id == campaign_id).order_by(SendJob.send_at.asc())).scalars()
    )
    drafts = list_campaign_drafts(db, campaign_id)
    contacts_rows = list_campaign_contacts(db, campaign_id)
    counts = campaign_counts(db, campaign_id)

    status_counts = Counter(job.status for job in jobs)
    sent_jobs = [job for job in jobs if job.status == "sent"]
    failed_like = (status_counts.get("failed", 0) + status_counts.get("skipped", 0))
    queued_like = (status_counts.get("queued", 0) + status_counts.get("retrying", 0))

    # MVP uses local outbox writes (no tracking pixel / reply mailbox webhook yet).
    opens = 0
    clicks = 0
    replies = 0
    open_rate = (opens / len(sent_jobs)) if sent_jobs else 0.0
    click_rate = (clicks / len(sent_jobs)) if sent_jobs else 0.0
    reply_rate = (replies / len(sent_jobs)) if sent_jobs else 0.0

    by_day: dict[str, dict[str, Any]] = {}
    for job in jobs:
        bucket_dt = job.sent_at or job.send_at
        if bucket_dt is None:
            continue
        date_key = bucket_dt.date().isoformat()
        row = by_day.setdefault(
            date_key,
            {
                "date": date_key,
                "queued": 0,
                "sent": 0,
                "failed": 0,
                "retrying": 0,
                "skipped": 0,
                "opens": 0,
                "clicks": 0,
                "replies": 0,
            },
        )
        row[job.status] = int(row.get(job.status, 0)) + 1

    avg_fit = 0.0
    fit_scores: list[int] = []
    for _, contact in contacts_rows:
        raw = contact.raw_data or {}
        fs = raw.get("fit_score")
        if isinstance(fs, (int, float)):
            fit_scores.append(int(fs))
    if fit_scores:
        avg_fit = round(sum(fit_scores) / len(fit_scores), 1)

    top_contacts = []
    for _, contact in sorted(
        contacts_rows,
        key=lambda pair: ((pair[1].raw_data or {}).get("fit_score") or 0),
        reverse=True,
    )[:5]:
        raw = contact.raw_data or {}
        top_contacts.append(
            {
                "contact_id": contact.id,
                "full_name": contact.full_name,
                "company": contact.company,
                "title": contact.title,
                "email": contact.email,
                "fit_score": raw.get("fit_score"),
                "fit_reasons": raw.get("fit_reasons") or [],
            }
        )

    return CampaignDashboardResponse(
        campaign_id=campaign_id,
        campaign_status=campaign.status,
        summary={
            "contacts_total": counts["contacts_total"],
            "contacts_selected": counts["contacts_selected"],
            "drafts_total": counts["drafts_total"],
            "drafts_approved": counts["drafts_approved"],
            "send_jobs_total": counts["send_jobs_total"],
            "queued": queued_like,
            "sent": status_counts.get("sent", 0),
            "failed_or_skipped": failed_like,
            "failed": status_counts.get("failed", 0),
            "skipped": status_counts.get("skipped", 0),
            "retrying": status_counts.get("retrying", 0),
            "cancelled": status_counts.get("cancelled", 0),
            "opens": opens,
            "clicks": clicks,
            "replies": replies,
            "open_rate": round(open_rate, 4),
            "click_rate": round(click_rate, 4),
            "reply_rate": round(reply_rate, 4),
            "tracking_enabled": False,
            "tracking_mode": "local_outbox_simulation",
            "avg_fit_score": avg_fit,
            "top_fit_contacts": top_contacts,
            "drafts_existing": len(drafts),
        },
        by_day=sorted(by_day.values(), key=lambda x: x["date"]),
        notes=[
            "MVP currently simulates send by writing .eml files to storage/outbox.",
            "Open/reply/click metrics are placeholders until Gmail tracking/webhook integration is enabled.",
        ],
    )


@router.get("/analytics/overview")
def analytics_overview(user_email: str, db: Session = Depends(get_db)):
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return {"aggregate": {}, "campaigns": [], "notes": []}

    campaign_rows = list(
        db.execute(
            select(Campaign, JobContext)
            .join(JobContext, Campaign.job_context_id == JobContext.id)
            .where(Campaign.user_id == user.id)
            .order_by(Campaign.created_at.desc())
        ).all()
    )

    out_campaigns: list[dict[str, Any]] = []
    aggregate = Counter()
    aggregate_fit_scores: list[int] = []
    for campaign, jc in campaign_rows:
        counts = campaign_counts(db, campaign.id)
        jobs = list(db.execute(select(SendJob).where(SendJob.campaign_id == campaign.id)).scalars())
        status_counts = Counter(job.status for job in jobs)
        contacts = list_campaign_contacts(db, campaign.id)
        fit_scores: list[int] = []
        for _, contact in contacts:
            raw = contact.raw_data or {}
            fs = raw.get("fit_score")
            if isinstance(fs, (int, float)):
                fit_scores.append(int(fs))
                aggregate_fit_scores.append(int(fs))

        campaign_summary = {
            "campaign_id": campaign.id,
            "job_name": jc.job_name,
            "company": jc.company,
            "status": campaign.status,
            "created_at": campaign.created_at.isoformat() if campaign.created_at else None,
            "contacts_total": counts["contacts_total"],
            "contacts_selected": counts["contacts_selected"],
            "drafts_total": counts["drafts_total"],
            "drafts_approved": counts["drafts_approved"],
            "send_jobs_total": counts["send_jobs_total"],
            "queued": int(status_counts.get("queued", 0) + status_counts.get("retrying", 0)),
            "sent": int(status_counts.get("sent", 0)),
            "failed": int(status_counts.get("failed", 0)),
            "skipped": int(status_counts.get("skipped", 0)),
            "failed_or_skipped": int(status_counts.get("failed", 0) + status_counts.get("skipped", 0)),
            "avg_fit_score": round(sum(fit_scores) / len(fit_scores), 1) if fit_scores else 0,
            "opens": 0,
            "clicks": 0,
            "replies": 0,
            "open_rate": 0,
            "click_rate": 0,
            "reply_rate": 0,
        }
        out_campaigns.append(campaign_summary)

        aggregate.update(
            {
                "contacts_total": counts["contacts_total"],
                "contacts_selected": counts["contacts_selected"],
                "drafts_total": counts["drafts_total"],
                "drafts_approved": counts["drafts_approved"],
                "send_jobs_total": counts["send_jobs_total"],
                "queued": campaign_summary["queued"],
                "sent": campaign_summary["sent"],
                "failed": campaign_summary["failed"],
                "skipped": campaign_summary["skipped"],
                "failed_or_skipped": campaign_summary["failed_or_skipped"],
                "opens": 0,
                "clicks": 0,
                "replies": 0,
            }
        )

    aggregate_payload = {
        **dict(aggregate),
        "campaign_count": len(out_campaigns),
        "avg_fit_score": round(sum(aggregate_fit_scores) / len(aggregate_fit_scores), 1) if aggregate_fit_scores else 0,
        "open_rate": 0,
        "click_rate": 0,
        "reply_rate": 0,
        "tracking_enabled": False,
    }
    return {
        "aggregate": aggregate_payload,
        "campaigns": out_campaigns,
        "notes": [
            "Open/reply metrics are placeholders until Gmail tracking and reply sync are enabled.",
            "Use campaign scope to inspect the current campaign separately.",
        ],
    }


@router.get("/send_jobs")
def list_send_jobs(user_email: str, campaign_id: str | None = None, db: Session = Depends(get_db)):
    email_norm = (user_email or "").strip().lower()
    if not email_norm:
        raise HTTPException(status_code=400, detail="user_email is required")
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None:
        return {"send_jobs": [], "counts": {}}

    rows = list(
        db.execute(
            select(SendJob, Campaign, EmailDraft, Contact, JobContext)
            .join(Campaign, SendJob.campaign_id == Campaign.id)
            .join(EmailDraft, SendJob.draft_id == EmailDraft.id)
            .join(Contact, EmailDraft.contact_id == Contact.id)
            .join(JobContext, Campaign.job_context_id == JobContext.id)
            .where(
                Campaign.user_id == user.id,
                *( [Campaign.id == campaign_id] if campaign_id else [] ),
            )
            .order_by(SendJob.send_at.desc())
        ).all()
    )
    counts = Counter(job.status for job, _, _, _, _ in rows)
    send_jobs = []
    for job, campaign, draft, contact, jc in rows:
        send_jobs.append(
            {
                "send_job_id": job.id,
                "campaign_id": campaign.id,
                "campaign_status": campaign.status,
                "job_name": jc.job_name,
                "target_company": jc.company,
                "status": job.status,
                "send_at": job.send_at.isoformat() if job.send_at else None,
                "sent_at": job.sent_at.isoformat() if job.sent_at else None,
                "attempts": job.attempts,
                "recipient": contact.full_name,
                "email": contact.email,
                "company": contact.company,
                "subject": draft.subject,
                "provider_message_id": job.provider_message_id,
                "error": job.last_error,
            }
        )
    return {"send_jobs": send_jobs, "counts": dict(counts)}


@router.post("/workers/process_due_jobs")
def run_worker_once(limit: int = 50, campaign_id: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    result = process_due_send_jobs(db, limit=limit, campaign_id=campaign_id)
    db.commit()
    return {"status": "ok", **result}
