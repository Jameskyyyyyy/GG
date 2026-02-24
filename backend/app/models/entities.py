from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from ..database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.utcnow()


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    job_contexts = relationship("JobContext", back_populates="user")
    campaigns = relationship("Campaign", back_populates="user")
    resumes = relationship("Resume", back_populates="user")
    google_oauth_credentials = relationship("GoogleOAuthCredential", back_populates="user", cascade="all, delete-orphan")


class JobContext(Base):
    __tablename__ = "job_contexts"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_name = Column(String(500), nullable=False)
    company = Column(String(255), nullable=False)
    city = Column(String(255), nullable=True)
    jd_text = Column(Text, nullable=True)
    extracted_keywords = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    user = relationship("User", back_populates="job_contexts")
    campaigns = relationship("Campaign", back_populates="job_context")


class Contact(Base):
    __tablename__ = "contacts"

    id = Column(String(36), primary_key=True, default=_uuid)
    full_name = Column(String(255), nullable=False)
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    title = Column(String(500), nullable=True)
    company = Column(String(255), nullable=True)
    city = Column(String(255), nullable=True)
    school = Column(String(255), nullable=True)
    linkedin_url = Column(String(1000), nullable=True, index=True)
    email = Column(String(320), nullable=True, index=True)
    source_tag = Column(String(255), nullable=True)
    raw_data = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    campaign_links = relationship("CampaignContact", back_populates="contact")
    drafts = relationship("EmailDraft", back_populates="contact")


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_context_id = Column(String(36), ForeignKey("job_contexts.id"), nullable=False, index=True)
    status = Column(String(50), nullable=False, default="drafting", index=True)
    send_mode = Column(String(50), nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    user = relationship("User", back_populates="campaigns")
    job_context = relationship("JobContext", back_populates="campaigns")
    campaign_contacts = relationship("CampaignContact", back_populates="campaign", cascade="all, delete-orphan")
    drafts = relationship("EmailDraft", back_populates="campaign", cascade="all, delete-orphan")
    send_jobs = relationship("SendJob", back_populates="campaign", cascade="all, delete-orphan")


class CampaignContact(Base):
    __tablename__ = "campaign_contacts"
    __table_args__ = (UniqueConstraint("campaign_id", "contact_id", name="uq_campaign_contact"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    campaign_id = Column(String(36), ForeignKey("campaigns.id"), nullable=False, index=True)
    contact_id = Column(String(36), ForeignKey("contacts.id"), nullable=False, index=True)
    selected_bool = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    campaign = relationship("Campaign", back_populates="campaign_contacts")
    contact = relationship("Contact", back_populates="campaign_links")


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    file_path = Column(String(1000), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_hash = Column(String(128), nullable=False, index=True)
    created_at = Column(DateTime, default=_now, nullable=False)

    user = relationship("User", back_populates="resumes")
    drafts = relationship("EmailDraft", back_populates="resume")


class EmailDraft(Base):
    __tablename__ = "email_drafts"

    id = Column(String(36), primary_key=True, default=_uuid)
    campaign_id = Column(String(36), ForeignKey("campaigns.id"), nullable=False, index=True)
    contact_id = Column(String(36), ForeignKey("contacts.id"), nullable=False, index=True)
    resume_id = Column(String(36), ForeignKey("resumes.id"), nullable=True, index=True)
    subject = Column(String(500), nullable=False)
    body = Column(Text, nullable=False)
    common_ground = Column(JSON, nullable=True)
    status = Column(String(50), nullable=False, default="generated", index=True)
    template_id = Column(String(50), nullable=True)
    tone = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    campaign = relationship("Campaign", back_populates="drafts")
    contact = relationship("Contact", back_populates="drafts")
    resume = relationship("Resume", back_populates="drafts")
    send_jobs = relationship("SendJob", back_populates="draft")


class SendJob(Base):
    __tablename__ = "send_jobs"

    id = Column(String(36), primary_key=True, default=_uuid)
    campaign_id = Column(String(36), ForeignKey("campaigns.id"), nullable=False, index=True)
    draft_id = Column(String(36), ForeignKey("email_drafts.id"), nullable=False, index=True)
    send_at = Column(DateTime, nullable=False, index=True)
    status = Column(String(50), nullable=False, default="queued", index=True)
    provider_message_id = Column(String(255), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    campaign = relationship("Campaign", back_populates="send_jobs")
    draft = relationship("EmailDraft", back_populates="send_jobs")


class GoogleOAuthCredential(Base):
    __tablename__ = "google_oauth_credentials"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    provider = Column(String(50), nullable=False, default="google", index=True)
    google_email = Column(String(255), nullable=True)
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    token_type = Column(String(50), nullable=True)
    scope = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, nullable=False)

    user = relationship("User", back_populates="google_oauth_credentials")
