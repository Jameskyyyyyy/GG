# HR Networking Outreach Platform (MVP)

End-to-end workflow built from your existing networking search logic and upgraded into a deployable website + API structure (not Streamlit for the primary UI):

1. `Job Setup`
2. `Generate Contacts` (reuses SerpAPI + existing filters)
3. `Upload Resume + Draft Emails`
4. `Preview & Edit`
5. `Schedule & Send`
6. `Dashboard` (send metrics + open/reply placeholders for MVP)
7. `Logs` (queue + export CSV)

## What Was Kept From Your Existing App

- SerpAPI Google search logic (`site:linkedin.com/in`)
- LinkedIn title parsing / seniority detection
- Company-domain matching + predicted email generation
- Existing finance recruiting filters (cities / schools / keywords / seniority / caps)

## Stack (MVP)

- Backend: `FastAPI` + `SQLAlchemy` + `SQLite`
- Frontend: website UI (`HTML/CSS/JS`) served by FastAPI at `/`
- Queue: scheduled `send_jobs` + worker loop scripts
- Sending: local `.eml` outbox simulation (`storage/outbox`) for safe demo / QA

## Project Structure

- `backend/app/main.py` FastAPI entrypoint
- `frontend/static/` website frontend assets (`index.html`, `styles.css`, `app.js`)
- `scripts/run_worker_loop.py` scheduled send worker loop
- `storage/resumes` uploaded resumes
- `storage/outbox` generated `.eml` drafts/sends
- `legacy_dashboard.py` your original dashboard (kept for reference)
- `frontend_streamlit/` legacy prototype UI (kept only for reference)

## Quick Start

```bash
cd /Users/jamesli/hr_network_app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SERPAPI_KEY='YOUR_SERPAPI_KEY'
```

Optional:

```bash
cp .env.example .env
```

## Run API

```bash
cd /Users/jamesli/hr_network_app
uvicorn backend.app.main:app --reload --port 8000
```

## Run Frontend (Workflow Website)

```bash
cd /Users/jamesli/hr_network_app
# Frontend is served by FastAPI
# Open http://127.0.0.1:8000/ in your browser
```

## Run Worker (Scheduled Sending Queue)

One-shot:

```bash
cd /Users/jamesli/hr_network_app
python3 scripts/run_worker_once.py
```

Loop:

```bash
cd /Users/jamesli/hr_network_app
python3 scripts/run_worker_loop.py
```

## Current MVP Notes

- Single-user (identified by `user_email`)
- Contacts / drafts / send queue are persisted in DB (not only session state)
- `Fit Score` is rules-based and shown in contact table + dashboard
- Dashboard includes `open/reply` metrics placeholders (0 by default) because MVP uses local outbox simulation and no tracking pixel/mailbox webhook yet

## Production Upgrade Path (Next)

- Gmail OAuth + Gmail draft/send API
- Reply/open tracking (webhooks + message sync)
- Redis + Celery workers
- Alembic migrations
- Auth / billing / multi-user teams
