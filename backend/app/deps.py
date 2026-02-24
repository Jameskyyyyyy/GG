from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from .database import get_db
from .models.entities import Campaign, JobContext
from .services.repository import get_campaign_or_404, get_job_context_or_404


def get_db_dep(db: Session = Depends(get_db)) -> Session:
    return db


def get_campaign(campaign_id: str, db: Session = Depends(get_db)) -> Campaign:
    campaign = get_campaign_or_404(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def get_job_context(job_context_id: str, db: Session = Depends(get_db)) -> JobContext:
    jc = get_job_context_or_404(db, job_context_id)
    if jc is None:
        raise HTTPException(status_code=404, detail="Job context not found")
    return jc
