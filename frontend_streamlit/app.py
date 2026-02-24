from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

import pandas as pd
import streamlit as st

from api_client import APIClient
from constants import (
    COMMON_COMPANIES,
    DEFAULT_SEND_WINDOWS,
    FINANCE_RECRUITING_SCHOOLS,
    FRONT_OFFICE_KEYWORDS,
    HR_KEYWORDS,
    SENIORITY_LEVELS,
    US_CITIES,
)


PAGES = [
    "Job Setup",
    "Generate Contacts",
    "Draft Emails",
    "Preview & Edit",
    "Schedule & Send",
    "Dashboard",
    "Logs",
]
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def apply_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
          --bb-black: #000000;
          --bb-panel: #050505;
          --bb-card: #0b0b0b;
          --bb-border: #2d2d2d;
          --bb-yellow: #fb8b1e;
          --bb-yellow-soft: #ff9f3d;
          --bb-white: #ffffff;
          --bb-muted: #b6bcc8;
        }
        .stApp {
          background: linear-gradient(180deg, #000000 0%, #030303 45%, #000000 100%);
          color: var(--bb-white);
        }
        [data-testid="stSidebar"] {
          background: #070707;
          border-right: 1px solid var(--bb-border);
        }
        [data-testid="stSidebar"] * {
          color: var(--bb-white) !important;
        }
        .main-header {
          border: 1px solid var(--bb-border);
          border-left: 4px solid var(--bb-yellow);
          border-radius: 12px;
          padding: 16px 18px;
          background: linear-gradient(90deg, rgba(12,12,12,0.95), rgba(5,14,31,0.85));
          margin-bottom: 14px;
        }
        .main-header .kicker {
          color: var(--bb-yellow);
          text-transform: uppercase;
          letter-spacing: .14em;
          font-size: .76rem;
          font-weight: 700;
        }
        .main-header .title {
          color: var(--bb-white);
          margin: .2rem 0 0;
          font-size: 2rem;
          font-weight: 800;
        }
        .main-header .sub {
          color: var(--bb-muted);
          margin-top: .4rem;
          font-size: .96rem;
        }
        .metric-card {
          border: 1px solid var(--bb-border);
          border-top: 2px solid var(--bb-yellow);
          background: linear-gradient(180deg, #0a0a0a 0%, #070c17 100%);
          border-radius: 10px;
          padding: 12px 14px;
          min-height: 112px;
        }
        .metric-card .label {
          color: #c0c6d2;
          font-size: 1.05rem;
          font-weight: 650;
          line-height: 1.2;
        }
        .metric-card .value {
          color: var(--bb-white);
          font-size: 2.1rem;
          font-weight: 780;
          margin-top: .35rem;
        }
        .section-title {
          color: var(--bb-yellow);
          font-size: .92rem;
          text-transform: uppercase;
          letter-spacing: .12em;
          font-weight: 700;
          margin: 4px 0 10px;
        }
        .panel {
          border: 1px solid var(--bb-border);
          border-radius: 12px;
          padding: 12px;
          background: rgba(9,9,9,.92);
        }
        .stButton > button, .stDownloadButton > button {
          background: var(--bb-yellow);
          color: #000 !important;
          border: none;
          font-weight: 700;
          border-radius: 10px;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
          background: var(--bb-yellow-soft);
        }
        textarea, input, [data-baseweb="select"] > div {
          background: #0c0c0c !important;
          color: white !important;
          border-color: var(--bb-border) !important;
        }
        .tiny {
          color: var(--bb-muted);
          font-size: .86rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def init_state() -> None:
    defaults = {
        "api_base_url": "http://127.0.0.1:8000",
        "user_email": "demo@local",
        "nav_page": "Job Setup",
        "job_context": None,
        "campaign": None,
        "contacts_df": None,
        "resume": None,
        "drafts_cache": None,
        "generate_filters": None,
        "preview_draft_id": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def api() -> APIClient:
    return APIClient(st.session_state.api_base_url)


def page_header(current_page: str) -> None:
    st.markdown(
        f"""
        <div class="main-header">
          <div class="kicker">Outreach Workflow</div>
          <div class="title">Finance Recruiting Intelligence Dashboard</div>
          <div class="sub">{current_page} · End-to-end outreach pipeline (job setup → contacts → drafts → schedule → dashboard/logs)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def metric_card(label: str, value: Any):
    st.markdown(
        f"""
        <div class="metric-card">
          <div class="label">{label}</div>
          <div class="value">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def call_api(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        st.error(str(exc))
        return None


def get_campaign_id() -> str | None:
    campaign = st.session_state.get("campaign") or {}
    return campaign.get("id") if isinstance(campaign, dict) else None


def get_job_context_id() -> str | None:
    jc = st.session_state.get("job_context") or {}
    return jc.get("id") if isinstance(jc, dict) else None


def refresh_campaign_detail(include_lists: bool = True) -> dict[str, Any] | None:
    campaign_id = get_campaign_id()
    if not campaign_id:
        return None
    detail = call_api(api().get_campaign, campaign_id, include_lists)
    if detail:
        st.session_state["campaign_detail"] = detail
        st.session_state["campaign"] = detail.get("campaign")
        st.session_state["job_context"] = detail.get("job_context")
    return detail


def ensure_campaign_detail() -> dict[str, Any] | None:
    detail = st.session_state.get("campaign_detail")
    if detail and detail.get("campaign", {}).get("id") == get_campaign_id():
        return detail
    return refresh_campaign_detail(include_lists=True)


def contacts_rows_to_df(rows: list[dict[str, Any]]) -> pd.DataFrame:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        raw = row.get("raw_data") or {}
        normalized.append(
            {
                "selected_bool": bool(row.get("selected_bool")),
                "id": row.get("id"),
                "Fit Score": int(row.get("fit_score") or raw.get("fit_score") or 0),
                "Fit Reasons": " | ".join((row.get("fit_reasons") or raw.get("fit_reasons") or [])[:4]),
                "Name": row.get("full_name") or "",
                "Title": row.get("title") or "",
                "Company": row.get("company") or "",
                "City": row.get("city") or "",
                "LinkedIn": row.get("linkedin_url") or "",
                "Email": row.get("email") or "N/A",
                "School": row.get("school") or "",
                "Keyword": row.get("source_tag") or "",
                "Target Level": raw.get("target_level", ""),
                "Detected Level": raw.get("detected_level", ""),
                "School Target": raw.get("school_target", ""),
                "Query": raw.get("query", ""),
            }
        )
    df = pd.DataFrame(normalized)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "selected_bool",
                "id",
                "Fit Score",
                "Fit Reasons",
                "Name",
                "Title",
                "Company",
                "City",
                "LinkedIn",
                "Email",
                "School",
                "Keyword",
                "Target Level",
                "Detected Level",
                "School Target",
                "Query",
            ]
        )
    return df


def load_contacts_into_state() -> pd.DataFrame:
    campaign_id = get_campaign_id()
    if not campaign_id:
        return contacts_rows_to_df([])
    rows = call_api(api().list_contacts, campaign_id) or []
    df = contacts_rows_to_df(rows)
    st.session_state["contacts_df"] = df
    return df


def current_contacts_df() -> pd.DataFrame:
    df = st.session_state.get("contacts_df")
    if isinstance(df, pd.DataFrame):
        return df
    return load_contacts_into_state()


def parse_keywords_text(value: str) -> list[str]:
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def default_generate_filters() -> dict[str, Any]:
    jc = st.session_state.get("job_context") or {}
    extracted = jc.get("extracted_keywords") or []
    company = jc.get("company") or ""
    city = jc.get("city") or "New York, NY"
    return {
        "companies_text": company,
        "selected_cities": [city] if city else ["New York, NY"],
        "selected_schools": [],
        "hr_keywords": [],
        "front_office_keywords": [],
        "custom_keywords_text": "\n".join(extracted),
        "seniority_levels": ["Analyst", "Associate"],
        "max_per_company": 10,
        "num_results_per_query": 10,
    }


def ensure_generate_filter_state() -> dict[str, Any]:
    data = st.session_state.get("generate_filters")
    if isinstance(data, dict):
        return data
    data = default_generate_filters()
    st.session_state["generate_filters"] = data
    return data


def persist_generate_filter_state(state_dict: dict[str, Any]) -> None:
    st.session_state["generate_filters"] = state_dict


def selected_contact_ids_from_df(df: pd.DataFrame) -> list[str]:
    if df.empty:
        return []
    sel = df[df["selected_bool"] == True]["id"].dropna().astype(str).tolist()  # noqa: E712
    return sel


def render_sidebar() -> str:
    with st.sidebar:
        st.markdown("### Control")
        st.text_input("API Base URL", key="api_base_url")
        st.text_input("User Email (MVP single-user id)", key="user_email")

        if st.button("Check API Health", use_container_width=True):
            result = call_api(api().health)
            if result:
                st.success(f"API: {result.get('status')}")

        st.markdown("---")
        st.markdown("### Workflow")
        page = st.radio("Page", PAGES, key="nav_page")

        st.markdown("---")
        jc = st.session_state.get("job_context") or {}
        camp = st.session_state.get("campaign") or {}
        st.caption(f"Job Context: {jc.get('id', '-')}")
        st.caption(f"Campaign: {camp.get('id', '-')}")
    return page


def page_job_setup() -> None:
    page_header("Job Setup")
    st.markdown('<div class="section-title">Create Job Context</div>', unsafe_allow_html=True)

    with st.form("job_setup_form"):
        c1, c2 = st.columns([2, 2])
        with c1:
            job_name = st.text_input("Job Name *", placeholder="e.g., Global Markets Summer Analyst")
            company_choice = st.selectbox("Company (dropdown)", COMMON_COMPANIES + ["Custom / Type manually"])
            manual_company = st.text_input("Company (manual input)", placeholder="Type company if not in dropdown")
            company = manual_company.strip() if manual_company.strip() else ("" if company_choice == "Custom / Type manually" else company_choice)
        with c2:
            city = st.selectbox("Location / City (optional)", ["(None)"] + US_CITIES, index=1)
            use_existing = st.checkbox("Use existing dashboard filters", value=True)
            jd_text = st.text_area(
                "JD Text (optional)",
                height=220,
                placeholder="Paste job description here for keyword extraction and email personalization.",
            )

        submitted = st.form_submit_button("Next → Generate Contacts", use_container_width=True)

    if submitted:
        if not job_name.strip():
            st.error("Job Name is required.")
            return
        if not company.strip():
            st.error("Company is required.")
            return

        jc_payload = {
            "user_email": st.session_state.user_email,
            "job_name": job_name.strip(),
            "company": company.strip(),
            "city": None if city == "(None)" else city,
            "jd_text": jd_text.strip() or None,
            "use_existing_dashboard_filters": use_existing,
        }
        jc = call_api(api().create_job_context, jc_payload)
        if not jc:
            return

        campaign = call_api(api().create_campaign, {"user_email": st.session_state.user_email, "job_context_id": jc["id"]})
        if not campaign:
            return

        st.session_state["job_context"] = jc
        st.session_state["campaign"] = campaign
        st.session_state["campaign_detail"] = None
        st.session_state["contacts_df"] = None
        st.session_state["resume"] = None
        st.session_state["drafts_cache"] = None
        st.session_state["preview_draft_id"] = None
        st.session_state["generate_filters"] = default_generate_filters()

        st.success(f"Created job context and campaign. Extracted {len(jc.get('extracted_keywords') or [])} JD keywords.")
        st.session_state.nav_page = "Generate Contacts"
        st.rerun()

    jc = st.session_state.get("job_context")
    if jc:
        st.markdown("---")
        st.write("Current job context:")
        st.json({
            "job_name": jc.get("job_name"),
            "company": jc.get("company"),
            "city": jc.get("city"),
            "extracted_keywords": jc.get("extracted_keywords"),
        })


def page_generate_contacts() -> None:
    page_header("Generate Contacts")
    campaign_id = get_campaign_id()
    jc = st.session_state.get("job_context") or {}
    if not campaign_id:
        st.warning("Create a job context/campaign first on Job Setup.")
        return

    filters_state = ensure_generate_filter_state()

    top = st.columns(4)
    with top[0]:
        metric_card("Job", jc.get("job_name") or "-")
    with top[1]:
        metric_card("Company", jc.get("company") or "-")
    with top[2]:
        metric_card("City", jc.get("city") or "-")
    with top[3]:
        metric_card("JD Keywords", len(jc.get("extracted_keywords") or []))

    st.markdown("<div class='section-title'>Search Filters</div>", unsafe_allow_html=True)
    with st.form("generate_contacts_form"):
        c1, c2 = st.columns([1.15, 1])
        with c1:
            companies_text = st.text_area(
                "Company list (one per line)",
                value=filters_state.get("companies_text", ""),
                height=150,
            )
            custom_keywords_text = st.text_area(
                "Custom search keywords (optional)",
                value=filters_state.get("custom_keywords_text", ""),
                height=120,
            )
            selected_schools = st.multiselect(
                "Target colleges / universities",
                FINANCE_RECRUITING_SCHOOLS,
                default=filters_state.get("selected_schools", []),
            )
        with c2:
            selected_cities = st.multiselect(
                "Target cities",
                US_CITIES,
                default=filters_state.get("selected_cities", ["New York, NY"]),
            )
            hr_keywords = st.multiselect(
                "HR / Recruiting keywords",
                HR_KEYWORDS,
                default=filters_state.get("hr_keywords", []),
            )
            front_office_keywords = st.multiselect(
                "Investment / Trading / Research keywords",
                FRONT_OFFICE_KEYWORDS,
                default=filters_state.get("front_office_keywords", []),
            )
            seniority_levels = st.multiselect(
                "Target seniority levels",
                SENIORITY_LEVELS,
                default=filters_state.get("seniority_levels", ["Analyst", "Associate"]),
            )
            num_results_per_query = st.slider(
                "Results per query",
                min_value=3,
                max_value=20,
                value=int(filters_state.get("num_results_per_query", 10)),
            )
            max_per_company = st.number_input(
                "Max contacts per company",
                min_value=1,
                max_value=100,
                value=int(filters_state.get("max_per_company", 10)),
                step=1,
            )

        generate_clicked = st.form_submit_button("Generate Contacts", use_container_width=True)

    if generate_clicked:
        new_state = {
            "companies_text": companies_text,
            "selected_cities": selected_cities,
            "selected_schools": selected_schools,
            "hr_keywords": hr_keywords,
            "front_office_keywords": front_office_keywords,
            "custom_keywords_text": custom_keywords_text,
            "seniority_levels": seniority_levels,
            "max_per_company": int(max_per_company),
            "num_results_per_query": int(num_results_per_query),
        }
        persist_generate_filter_state(new_state)

        payload = {
            "companies": [c.strip() for c in companies_text.splitlines() if c.strip()],
            "selected_cities": selected_cities,
            "selected_schools": selected_schools,
            "hr_keywords": hr_keywords,
            "front_office_keywords": front_office_keywords,
            "custom_keywords": parse_keywords_text(custom_keywords_text),
            "seniority_levels": seniority_levels,
            "max_per_company": int(max_per_company),
            "num_results_per_query": int(num_results_per_query),
        }
        result = call_api(api().generate_contacts, campaign_id, payload)
        if result:
            # Reload full campaign contact set so repeated generations accumulate in the UI.
            load_contacts_into_state()
            refresh_campaign_detail(include_lists=True)
            st.success(f"Generated {result.get('total_generated', 0)} contacts.")

    df = current_contacts_df()

    if df.empty:
        st.info("No contacts yet. Run Generate Contacts to populate the table.")
        return

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card("Contacts", len(df))
    with c2:
        metric_card("Selected", int(df["selected_bool"].sum()))
    with c3:
        metric_card("Companies", df["Company"].replace("", pd.NA).dropna().nunique())
    with c4:
        metric_card("Avg Fit", round(pd.to_numeric(df["Fit Score"], errors="coerce").fillna(0).mean(), 1))

    st.markdown("<div class='section-title'>Review & Select Contacts</div>", unsafe_allow_html=True)
    fc1, fc2, fc3, fc4 = st.columns(4)
    with fc1:
        filter_company = st.multiselect("Filter company", sorted([x for x in df["Company"].dropna().unique().tolist() if x]))
    with fc2:
        filter_city = st.multiselect("Filter city", sorted([x for x in df["City"].dropna().unique().tolist() if x]))
    with fc3:
        filter_level = st.multiselect("Filter detected level", sorted([x for x in df["Detected Level"].dropna().unique().tolist() if x]))
    with fc4:
        title_search = st.text_input("Filter title contains")
    score_floor = st.slider("Minimum fit score", min_value=0, max_value=100, value=0, step=5)

    mask = pd.Series([True] * len(df), index=df.index)
    if filter_company:
        mask &= df["Company"].isin(filter_company)
    if filter_city:
        mask &= df["City"].isin(filter_city)
    if filter_level:
        mask &= df["Detected Level"].isin(filter_level)
    if title_search.strip():
        mask &= df["Title"].str.contains(title_search.strip(), case=False, na=False)
    mask &= pd.to_numeric(df["Fit Score"], errors="coerce").fillna(0) >= score_floor

    view_df = df.loc[mask].copy()
    edited_view = st.data_editor(
        view_df,
        height=520,
        use_container_width=True,
        hide_index=True,
        column_config={
            "selected_bool": st.column_config.CheckboxColumn("Select", help="Reach out to this contact"),
            "id": st.column_config.TextColumn("ID", width="small"),
            "Fit Score": st.column_config.NumberColumn("Fit Score", help="Rules-based suitability score (0-100)", format="%d"),
            "LinkedIn": st.column_config.LinkColumn("LinkedIn"),
            "Query": st.column_config.TextColumn("Query", width="large"),
            "Fit Reasons": st.column_config.TextColumn("Fit Rationale", width="large"),
        },
        disabled=[
            "id",
            "Fit Score",
            "Fit Reasons",
            "Name",
            "Title",
            "Company",
            "City",
            "LinkedIn",
            "Email",
            "School",
            "Keyword",
            "Target Level",
            "Detected Level",
            "School Target",
            "Query",
        ],
    )

    if isinstance(edited_view, pd.DataFrame) and not edited_view.empty:
        sel_map = dict(zip(edited_view["id"].astype(str), edited_view["selected_bool"].astype(bool)))
        st.session_state["contacts_df"] = df.assign(
            selected_bool=df.apply(lambda r: sel_map.get(str(r["id"]), bool(r["selected_bool"])), axis=1)
        )
        df = st.session_state["contacts_df"]

    selected_count = len(selected_contact_ids_from_df(df))
    b1, b2 = st.columns([3, 1])
    with b1:
        st.caption("Tip: use column headers to sort; filters above narrow the editable view.")
    with b2:
        if st.button(f"Create Outreach List (Selected {selected_count})", use_container_width=True):
            selected_ids = selected_contact_ids_from_df(df)
            all_ids = df["id"].dropna().astype(str).tolist()
            deselected_ids = [cid for cid in all_ids if cid not in set(selected_ids)]
            if selected_ids:
                call_api(api().select_contacts, campaign_id, selected_ids, True)
            if deselected_ids:
                call_api(api().select_contacts, campaign_id, deselected_ids, False)
            refresh_campaign_detail(include_lists=True)
            st.success(f"Saved outreach list with {len(selected_ids)} selected contacts.")
            st.session_state.nav_page = "Draft Emails"
            st.rerun()


def page_draft_emails() -> None:
    page_header("Upload Resume + Draft Emails")
    campaign_id = get_campaign_id()
    if not campaign_id:
        st.warning("Create a campaign first.")
        return

    detail = ensure_campaign_detail() or {}
    selected_count = detail.get("contacts_selected", 0)

    m1, m2, m3 = st.columns(3)
    with m1:
        metric_card("Selected Contacts", selected_count)
    with m2:
        metric_card("Drafts Existing", detail.get("drafts_total", 0))
    with m3:
        resume_state = st.session_state.get("resume") or {}
        metric_card("Resume", "Uploaded" if resume_state.get("id") else "Missing")

    if not selected_count:
        st.warning("No selected contacts yet. Go to Generate Contacts and create an outreach list.")
        return

    st.markdown("<div class='section-title'>Resume & Draft Settings</div>", unsafe_allow_html=True)
    uploaded_file = st.file_uploader("Upload resume (PDF/DOCX)", type=["pdf", "docx"])

    c1, c2 = st.columns(2)
    with c1:
        template_label = st.selectbox("Email template", ["Template A", "Template B"], index=0)
        tone_label = st.selectbox("Tone", ["More formal", "More casual"], index=0)
    with c2:
        use_common_ground = st.checkbox("Generate common ground", value=True)
        user_profile_text = st.text_area(
            "Your background / profile (optional)",
            height=110,
            placeholder="e.g., Booth MFin, structured products internship, interested in rates/markets...",
        )

    u1, u2 = st.columns([1, 2])
    with u1:
        if st.button("Upload Resume", use_container_width=True):
            if not uploaded_file:
                st.error("Please choose a resume file first.")
            else:
                resume_resp = call_api(
                    api().upload_resume,
                    st.session_state.user_email,
                    uploaded_file.name,
                    uploaded_file.getvalue(),
                    uploaded_file.type or "application/octet-stream",
                )
                if resume_resp:
                    st.session_state["resume"] = resume_resp
                    st.success(f"Uploaded {resume_resp.get('file_name')}")
    with u2:
        resume_state = st.session_state.get("resume") or {}
        if resume_state.get("id"):
            st.caption(f"Current resume: {resume_state.get('file_name')} ({resume_state.get('id')})")
        else:
            st.caption("No resume uploaded yet.")

    if st.button("Generate Drafts", use_container_width=True):
        resume_state = st.session_state.get("resume") or {}
        if not resume_state.get("id"):
            st.error("Resume is required. Upload it before generating drafts.")
            return

        payload = {
            "resume_id": resume_state["id"],
            "template_id": "template_a" if template_label == "Template A" else "template_b",
            "tone": "formal" if tone_label == "More formal" else "casual",
            "user_profile_text": user_profile_text.strip() or None,
            "use_common_ground": bool(use_common_ground),
            "jd_text": (st.session_state.get("job_context") or {}).get("jd_text"),
        }
        result = call_api(api().generate_drafts, campaign_id, payload)
        if result:
            st.session_state["drafts_cache"] = result.get("drafts") or []
            refresh_campaign_detail(include_lists=True)
            st.success(f"Generated/updated {result.get('created_count', 0)} drafts.")
            st.session_state.nav_page = "Preview & Edit"
            st.rerun()


def page_preview_edit() -> None:
    page_header("Draft Preview & Edit")
    campaign_id = get_campaign_id()
    if not campaign_id:
        st.warning("Create a campaign first.")
        return

    detail = ensure_campaign_detail()
    if not detail:
        return

    drafts = detail.get("drafts") or []
    contacts = {c.get("id"): c for c in (detail.get("contacts") or [])}

    if not drafts:
        st.info("No drafts yet. Go to Draft Emails page and generate drafts.")
        return

    approved_count = len([d for d in drafts if d.get("status") == "approved"])
    c1, c2, c3 = st.columns(3)
    with c1:
        metric_card("Drafts", len(drafts))
    with c2:
        metric_card("Approved", approved_count)
    with c3:
        metric_card("Pending", len(drafts) - approved_count)

    draft_labels: list[tuple[str, str]] = []
    for idx, d in enumerate(drafts, start=1):
        contact = contacts.get(d.get("contact_id"), {})
        email = contact.get("email") or "N/A"
        label = f"{idx:02d}. {contact.get('full_name', d.get('contact_id'))} | {contact.get('company', '')} | {d.get('status')} | {email}"
        draft_labels.append((label, d.get("id")))

    if st.session_state.get("preview_draft_id") not in {did for _, did in draft_labels}:
        st.session_state["preview_draft_id"] = draft_labels[0][1]

    left, right = st.columns([1.2, 2.4])
    with left:
        st.markdown("<div class='section-title'>Draft List</div>", unsafe_allow_html=True)
        label_to_id = {lbl: did for lbl, did in draft_labels}
        selected_label = st.radio(
            "Select draft",
            options=[lbl for lbl, _ in draft_labels],
            index=[did for _, did in draft_labels].index(st.session_state["preview_draft_id"]),
            label_visibility="collapsed",
        )
        st.session_state["preview_draft_id"] = label_to_id[selected_label]

        st.markdown("<div class='section-title'>Bulk Actions</div>", unsafe_allow_html=True)
        bulk_labels = st.multiselect("Select drafts to approve", [lbl for lbl, _ in draft_labels])
        b1, b2 = st.columns(2)
        with b1:
            if st.button("Approve selected", use_container_width=True):
                ids = [label_to_id[lbl] for lbl in bulk_labels]
                if not ids:
                    st.warning("No drafts selected.")
                else:
                    result = call_api(api().approve_drafts, ids)
                    if result:
                        st.success(f"Approved {result.get('approved_count', 0)} drafts.")
                        refresh_campaign_detail(include_lists=True)
                        st.rerun()
        with b2:
            if st.button("Approve all", use_container_width=True):
                ids = [did for _, did in draft_labels]
                result = call_api(api().approve_drafts, ids)
                if result:
                    st.success(f"Approved {result.get('approved_count', 0)} drafts.")
                    refresh_campaign_detail(include_lists=True)
                    st.rerun()

        if st.button("Go to Schedule & Send", use_container_width=True):
            st.session_state.nav_page = "Schedule & Send"
            st.rerun()

    with right:
        current_id = st.session_state["preview_draft_id"]
        current_draft = next((d for d in drafts if d.get("id") == current_id), None)
        if not current_draft:
            st.warning("Draft not found.")
            return

        contact = contacts.get(current_draft.get("contact_id"), {})
        st.markdown("<div class='section-title'>Draft Details</div>", unsafe_allow_html=True)

        email = contact.get("email") or "N/A"
        if email == "N/A":
            st.warning("Recipient email missing. This draft will be skipped during sending unless email is filled by a later regeneration or manual contact update.")
        else:
            st.caption(f"Recipient: {contact.get('full_name', '')} <{email}>")

        st.caption(f"Attachment: {'resume attached ✅' if current_draft.get('resume_id') else 'no resume'}")
        st.caption(f"Status: {current_draft.get('status')}")

        subject_val = st.text_input("Subject", value=current_draft.get("subject", ""), key=f"subject_{current_id}")
        body_val = st.text_area("Body", value=current_draft.get("body", ""), height=320, key=f"body_{current_id}")

        common_ground = current_draft.get("common_ground") or []
        st.markdown("**Common ground (rules-based)**")
        if common_ground:
            for bullet in common_ground:
                st.write(f"- {bullet}")
        else:
            st.caption("No common ground generated.")

        if st.button("Save Draft Changes", use_container_width=True):
            payload = {"subject": subject_val, "body": body_val}
            updated = call_api(api().update_draft, current_id, payload)
            if updated:
                st.success("Draft updated.")
                refresh_campaign_detail(include_lists=True)
                st.rerun()


def page_schedule_send() -> None:
    page_header("Schedule & Send")
    campaign_id = get_campaign_id()
    if not campaign_id:
        st.warning("Create a campaign first.")
        return

    detail = ensure_campaign_detail() or {}
    drafts = detail.get("drafts") or []
    approved_drafts = [d for d in drafts if d.get("status") == "approved"]

    c1, c2, c3 = st.columns(3)
    with c1:
        metric_card("Approved Drafts", len(approved_drafts))
    with c2:
        metric_card("Queued Jobs", detail.get("send_jobs_total", 0))
    with c3:
        metric_card("Campaign Status", (detail.get("campaign") or {}).get("status", "-"))

    if not approved_drafts:
        st.warning("No approved drafts available. Approve drafts first on Preview & Edit.")
        return

    st.markdown("<div class='section-title'>Schedule Parameters</div>", unsafe_allow_html=True)
    p1, p2 = st.columns(2)
    with p1:
        send_account = st.selectbox("Sending account", ["gmail"], index=0)
        send_mode_label = st.radio("Send mode", ["Create drafts only", "Send scheduled"], index=0)
        start_date = st.date_input("Start date", value=date.today())
        start_time = st.time_input("Start time", value=time(hour=9, minute=30))
    with p2:
        daily_cap = st.number_input("Daily cap", min_value=1, max_value=500, value=50, step=1)
        hourly_cap = st.number_input("Hourly cap", min_value=1, max_value=100, value=15, step=1)
        delay_min = st.number_input("Random delay min (seconds)", min_value=0, max_value=3600, value=40, step=5)
        delay_max = st.number_input("Random delay max (seconds)", min_value=0, max_value=7200, value=140, step=5)

    if int(delay_max) < int(delay_min):
        st.error("Random delay max must be >= min.")
        return

    st.markdown("<div class='section-title'>Sending Windows</div>", unsafe_allow_html=True)
    window_payload: list[dict[str, Any]] = []
    for idx, default_win in enumerate(DEFAULT_SEND_WINDOWS, start=1):
        with st.expander(default_win["label"], expanded=True):
            win_cols = st.columns(3)
            with win_cols[0]:
                weekdays_labels = st.multiselect(
                    f"Weekdays #{idx}",
                    WEEKDAY_LABELS,
                    default=[WEEKDAY_LABELS[i] for i in default_win["weekdays"]],
                    key=f"win_days_{idx}",
                )
            with win_cols[1]:
                start_str = st.text_input(f"Start #{idx} (HH:MM)", value=default_win["start"], key=f"win_start_{idx}")
            with win_cols[2]:
                end_str = st.text_input(f"End #{idx} (HH:MM)", value=default_win["end"], key=f"win_end_{idx}")

            weekdays_idx = [WEEKDAY_LABELS.index(lbl) for lbl in weekdays_labels if lbl in WEEKDAY_LABELS]
            if weekdays_idx and start_str and end_str:
                window_payload.append({"weekdays": weekdays_idx, "start": start_str, "end": end_str})

    if st.button("Create Send Queue", use_container_width=True):
        payload = {
            "sending_account": send_account,
            "start_datetime": datetime.combine(start_date, start_time).isoformat(),
            "windows": window_payload,
            "daily_cap": int(daily_cap),
            "hourly_cap": int(hourly_cap),
            "random_delay_min_seconds": int(delay_min),
            "random_delay_max_seconds": int(delay_max),
            "send_mode": "create_drafts_only" if send_mode_label == "Create drafts only" else "send_scheduled",
        }
        result = call_api(api().schedule_send, campaign_id, payload)
        if result:
            st.success(f"Created {result.get('send_jobs_created', 0)} send jobs.")
            refresh_campaign_detail(include_lists=True)
            st.session_state.nav_page = "Logs"
            st.rerun()


def page_dashboard() -> None:
    page_header("Campaign Dashboard")
    campaign_id = get_campaign_id()
    if not campaign_id:
        st.warning("Create a campaign first.")
        return

    detail = ensure_campaign_detail() or {}
    dashboard = call_api(api().campaign_dashboard, campaign_id) or {}
    summary = dashboard.get("summary") or {}

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        metric_card("Selected", summary.get("contacts_selected", detail.get("contacts_selected", 0)))
    with c2:
        metric_card("Approved", summary.get("drafts_approved", detail.get("drafts_approved", 0)))
    with c3:
        metric_card("Sent", summary.get("sent", 0))
    with c4:
        metric_card("Open", summary.get("opens", 0))
    with c5:
        metric_card("Reply", summary.get("replies", 0))

    c6, c7, c8, c9 = st.columns(4)
    with c6:
        metric_card("Queued", summary.get("queued", 0))
    with c7:
        metric_card("Failed/Skipped", summary.get("failed_or_skipped", 0))
    with c8:
        metric_card("Avg Fit", summary.get("avg_fit_score", 0))
    with c9:
        status_label = (detail.get("campaign") or {}).get("status") or dashboard.get("campaign_status") or "-"
        metric_card("Status", status_label)

    notes = dashboard.get("notes") or []
    if notes:
        for note in notes:
            st.info(note)

    st.markdown("<div class='section-title'>Rates</div>", unsafe_allow_html=True)
    r1, r2, r3 = st.columns(3)
    with r1:
        open_rate = float(summary.get("open_rate") or 0) * 100
        metric_card("Open Rate", f"{open_rate:.1f}%")
    with r2:
        reply_rate = float(summary.get("reply_rate") or 0) * 100
        metric_card("Reply Rate", f"{reply_rate:.1f}%")
    with r3:
        metric_card("Tracking", "MVP Off" if not summary.get("tracking_enabled") else "On")

    st.markdown("<div class='section-title'>Daily Activity</div>", unsafe_allow_html=True)
    day_rows = dashboard.get("by_day") or []
    if day_rows:
        day_df = pd.DataFrame(day_rows).sort_values("date")
        st.dataframe(day_df, use_container_width=True, hide_index=True, height=260)
        if {"date", "queued", "sent", "failed", "skipped"}.issubset(set(day_df.columns)):
            chart_df = day_df.set_index("date")[["queued", "sent", "failed", "skipped"]]
            st.bar_chart(chart_df, use_container_width=True)
    else:
        st.caption("No send activity yet.")

    st.markdown("<div class='section-title'>Top Fit Contacts</div>", unsafe_allow_html=True)
    top_fit = summary.get("top_fit_contacts") or []
    if top_fit:
        top_df = pd.DataFrame(top_fit)
        if "fit_reasons" in top_df.columns:
            top_df["fit_reasons"] = top_df["fit_reasons"].apply(
                lambda x: " | ".join(x) if isinstance(x, list) else str(x or "")
            )
        st.dataframe(top_df, use_container_width=True, hide_index=True, height=280)
    else:
        st.caption("No contacts available yet.")


def page_logs() -> None:
    page_header("Sending Queue & Logs")
    campaign_id = get_campaign_id()
    if not campaign_id:
        st.warning("Create a campaign first.")
        return

    top_actions = st.columns(6)
    with top_actions[0]:
        if st.button("Refresh", use_container_width=True):
            refresh_campaign_detail(include_lists=True)
            st.rerun()
    with top_actions[1]:
        if st.button("Process Due Jobs", use_container_width=True):
            result = call_api(api().run_worker_once, 100)
            if result:
                st.success(f"Worker processed={result.get('processed', 0)} sent={result.get('sent', 0)}")
                refresh_campaign_detail(include_lists=True)
                st.rerun()
    with top_actions[2]:
        if st.button("Pause", use_container_width=True):
            if call_api(api().pause_campaign, campaign_id):
                refresh_campaign_detail(include_lists=True)
                st.rerun()
    with top_actions[3]:
        if st.button("Resume", use_container_width=True):
            if call_api(api().resume_campaign, campaign_id):
                refresh_campaign_detail(include_lists=True)
                st.rerun()
    with top_actions[4]:
        if st.button("Cancel Remaining", use_container_width=True):
            if call_api(api().cancel_campaign, campaign_id):
                refresh_campaign_detail(include_lists=True)
                st.rerun()
    with top_actions[5]:
        st.caption("Use worker loop script for continuous processing.")

    logs = call_api(api().campaign_logs, campaign_id) or {}
    detail = ensure_campaign_detail() or {}
    campaign = detail.get("campaign") or {}

    counts = logs.get("counts") or {}
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card("Campaign Status", campaign.get("status", "-"))
    with c2:
        metric_card("Queued", counts.get("queued", 0) + counts.get("retrying", 0))
    with c3:
        metric_card("Sent", counts.get("sent", 0))
    with c4:
        metric_card("Failed/Skipped", counts.get("failed", 0) + counts.get("skipped", 0))

    drafts_by_id = {d.get("id"): d for d in (detail.get("drafts") or [])}
    contacts_by_id = {c.get("id"): c for c in (detail.get("contacts") or [])}

    rows = []
    for job in logs.get("send_jobs") or []:
        draft = drafts_by_id.get(job.get("draft_id"), {})
        contact = contacts_by_id.get(draft.get("contact_id"), {})
        rows.append(
            {
                "send_job_id": job.get("id"),
                "status": job.get("status"),
                "send_at": job.get("send_at"),
                "sent_at": job.get("sent_at"),
                "attempts": job.get("attempts"),
                "recipient": contact.get("full_name"),
                "email": contact.get("email"),
                "company": contact.get("company"),
                "subject": draft.get("subject"),
                "provider_message_id": job.get("provider_message_id"),
                "error": job.get("last_error"),
            }
        )

    df = pd.DataFrame(rows)
    st.markdown("<div class='section-title'>Queue & Logs</div>", unsafe_allow_html=True)
    if df.empty:
        st.info("No send jobs yet. Schedule approved drafts first.")
        return

    st.dataframe(df, use_container_width=True, hide_index=True, height=460)
    csv_data = df.to_csv(index=False).encode("utf-8")
    st.download_button("Export Logs (CSV)", data=csv_data, file_name=f"campaign_{campaign_id}_logs.csv", mime="text/csv")


def main() -> None:
    st.set_page_config(page_title="Recruiting Outreach Platform", layout="wide")
    apply_theme()
    init_state()
    page = render_sidebar()

    pages = {
        "Job Setup": page_job_setup,
        "Generate Contacts": page_generate_contacts,
        "Draft Emails": page_draft_emails,
        "Preview & Edit": page_preview_edit,
        "Schedule & Send": page_schedule_send,
        "Dashboard": page_dashboard,
        "Logs": page_logs,
    }
    pages[page]()


if __name__ == "__main__":
    main()
