from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class BaseOut(BaseModel):
    class Config:
        from_attributes = True


class UserRef(BaseModel):
    email: str


class UserEmailIn(BaseModel):
    user_email: str


class JobContextCreate(BaseModel):
    user_email: str = Field(..., description="Single-user MVP can use any email identifier")
    job_name: str
    company: str
    city: str | None = None
    jd_text: str | None = None
    use_existing_dashboard_filters: bool = True


class JobContextOut(BaseOut):
    id: str
    user_id: str
    job_name: str
    company: str
    city: str | None = None
    jd_text: str | None = None
    extracted_keywords: list[str] | None = None
    created_at: datetime


class CampaignCreate(BaseModel):
    user_email: str
    job_context_id: str


class CampaignSetupUpdateIn(BaseModel):
    campaign_name: str
    primary_company: str
    primary_city: str | None = None
    jd_text: str | None = None
    companies: list[str] = []
    cities: list[str] = []
    schools: list[str] = []
    hr_keywords: list[str] = []
    front_office_keywords: list[str] = []
    custom_keywords: list[str] = []
    seniority_levels: list[str] = []
    max_per_company: int | None = None


class CampaignRenameIn(BaseModel):
    name: str


class CampaignSummary(BaseOut):
    id: str
    user_id: str
    job_context_id: str
    status: str
    send_mode: str | None = None
    created_at: datetime
    updated_at: datetime


class FiltersIn(BaseModel):
    companies: list[str]
    selected_cities: list[str] = []
    selected_schools: list[str] = []
    hr_keywords: list[str] = []
    front_office_keywords: list[str] = []
    custom_keywords: list[str] = []
    seniority_levels: list[str] = []
    max_per_company: int = 10
    num_results_per_query: int = 10
    precision_mode: Literal["strict", "balanced", "search"] = "search"
    replace_existing_contacts: bool = False
    avoid_previously_emailed_contacts: bool = False


class ContactOut(BaseOut):
    id: str
    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    company: str | None = None
    city: str | None = None
    school: str | None = None
    linkedin_url: str | None = None
    email: str | None = None
    source_tag: str | None = None
    raw_data: dict[str, Any] | None = None
    fit_score: int | None = None
    fit_reasons: list[str] | None = None
    selected_bool: bool | None = None


class ContactUpdateIn(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    full_name: str | None = None
    title: str | None = None
    company: str | None = None
    city: str | None = None
    linkedin_url: str | None = None
    email: str | None = None


class GenerateContactsResponse(BaseModel):
    campaign_id: str
    total_generated: int
    contacts: list[ContactOut]


class SelectContactsIn(BaseModel):
    contact_ids: list[str]
    selected: bool = True


class SelectContactsResponse(BaseModel):
    campaign_id: str
    selected_count: int


class ResumeUploadResponse(BaseModel):
    id: str
    file_name: str
    file_path: str
    file_hash: str
    created_at: datetime


class DraftGenerateIn(BaseModel):
    resume_id: str | None = None
    template_id: str = "template_a"
    tone: Literal["formal", "casual"] = "formal"
    user_profile_text: str | None = None
    use_common_ground: bool = True
    jd_text: str | None = None
    custom_template_subject: str | None = None
    custom_template_body: str | None = None


class EmailDraftOut(BaseOut):
    id: str
    campaign_id: str
    contact_id: str
    resume_id: str | None = None
    subject: str
    body: str
    common_ground: list[str] | None = None
    status: str
    template_id: str | None = None
    tone: str | None = None
    created_at: datetime
    updated_at: datetime


class DraftGenerateResponse(BaseModel):
    campaign_id: str
    created_count: int
    drafts: list[EmailDraftOut]


class DraftUpdateIn(BaseModel):
    subject: str | None = None
    body: str | None = None


class ApproveDraftsIn(BaseModel):
    draft_ids: list[str] | None = None
    approve_all: bool = False


class ApproveDraftsResponse(BaseModel):
    approved_count: int


class ScheduleWindow(BaseModel):
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], description="0=Mon .. 6=Sun")
    start: str = Field(..., description="HH:MM")
    end: str = Field(..., description="HH:MM")


class ScheduleSendIn(BaseModel):
    sending_account: str = Field(default="gmail")
    start_datetime: datetime
    windows: list[ScheduleWindow] | None = None
    daily_cap: int = 20
    hourly_cap: int = 15
    random_delay_min_seconds: int = 40
    random_delay_max_seconds: int = 140
    send_mode: Literal["create_drafts_only", "send_scheduled"] = "create_drafts_only"


class ScheduleSendResponse(BaseModel):
    campaign_id: str
    send_jobs_created: int
    status: str


class SendJobOut(BaseOut):
    id: str
    campaign_id: str
    draft_id: str
    send_at: datetime
    status: str
    provider_message_id: str | None = None
    attempts: int
    last_error: str | None = None
    sent_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CampaignLogsResponse(BaseModel):
    campaign_id: str
    campaign_status: str
    counts: dict[str, int]
    send_jobs: list[SendJobOut]


class CampaignDashboardResponse(BaseModel):
    campaign_id: str
    campaign_status: str
    summary: dict[str, Any]
    by_day: list[dict[str, Any]]
    notes: list[str] = []


class CampaignDetailResponse(BaseModel):
    campaign: CampaignSummary
    job_context: JobContextOut
    contacts_total: int
    contacts_selected: int
    drafts_total: int
    drafts_approved: int
    send_jobs_total: int
    drafts: list[EmailDraftOut] = []
    contacts: list[ContactOut] = []


class StatusResponse(BaseModel):
    campaign_id: str
    status: str
