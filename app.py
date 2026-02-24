import streamlit as st
import pandas as pd
import re
import io
from pathlib import Path

from search import google_search
from title_parser import parse_title
from domains import COMPANY_DOMAINS

# =====================================================
# Company Normalization (SAFE & CONTROLLED)
# =====================================================

DIVISION_PATTERNS = [
    r"investment management$",
    r"asset management$",
    r"global advisors$",
    r"wealth management$",
    r"private wealth$",
    r"investors$",
    r"capital management$",
    r"capital$",
    r"corporation$",
    r"management$",
    r"associates$",
    r"financial$",
    r"global advisors$",
    r"global investor$",
    r"strategic advisors$",
    r"investment corporation$",
    r"investment group$",
    r"investments$",
    r"technology$",
    r"technologies$",
    r"company$",
    r"&$",
    r"strategy$",
    r"ETFs$",
    r"markets$",
    r"investment$",
    r"investments$",
    r"global$",
    r"inc$",
    r"llc$",
    r"ltd$",
    r"co$",
    r"corp$",
    r"plc$",
]

COMPANY_WHITELIST = {
    "neuberger berman",
    "t. rowe price",
    "lord abbett",
    "janus henderson",
    "fidelity investments",
    "capital group",
    "vanguard",
    "pimco",
}

def normalize_company_name(raw: str) -> str:
    name = raw.strip()
    name_lower = name.lower()

    # White-list protection
    if name_lower in COMPANY_WHITELIST:
        return name

    # Remove only very explicit division suffixes
    for pattern in DIVISION_PATTERNS:
        if re.search(pattern, name_lower):
            name = re.sub(pattern, "", name, flags=re.IGNORECASE).strip()
            break

    return name

# =====================================================
# Name Cleaning
# =====================================================

def clean_full_name(raw_name: str):
    full_name = raw_name.strip()

    name = re.sub(r"\(.*?\)", "", full_name)   # remove parentheses
    name = name.split(",")[0]                  # remove credentials
    name = name.replace(".", "")               # remove dots
    name = re.sub(r"\s+", " ", name).strip()   # normalize spaces

    parts = name.split(" ")

    if len(parts) < 2:
        return name, parts[0], ""

    return name, parts[0], parts[-1]

# =====================================================
# Domain Lookup
# =====================================================

def normalize_lookup_text(value: str) -> str:
    normalized = (value or "").strip().lower().replace("&", " and ")
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


GENERIC_COMPANY_TOKENS = {
    "and",
    "co",
    "company",
    "companies",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "llc",
    "ltd",
    "limited",
    "lp",
    "llp",
    "plc",
    "group",
    "holdings",
    "global",
    "international",
    "financial",
    "securities",
    "capital",
    "management",
    "asset",
    "assets",
    "investments",
    "investment",
    "partners",
    "partner",
    "advisors",
    "advisor",
    "associates",
    "bank",
}


def meaningful_company_tokens(value: str) -> set[str]:
    normalized = normalize_lookup_text(value)
    return {
        token
        for token in normalized.split()
        if token and token not in GENERIC_COMPANY_TOKENS and len(token) >= 2
    }


def lookup_domain(company_name: str):
    company_norm = normalize_lookup_text(company_name)
    if not company_norm:
        return None

    company_tokens = meaningful_company_tokens(company_name)
    best_match_domain = None
    best_match_score = 0

    for key, domain in COMPANY_DOMAINS.items():
        key_norm = normalize_lookup_text(key)
        if not key_norm:
            continue

        if company_norm == key_norm:
            return domain

        key_tokens = meaningful_company_tokens(key)
        score = 0

        if len(company_norm) >= 4 and company_norm not in GENERIC_COMPANY_TOKENS:
            if key_norm in company_norm or company_norm in key_norm:
                score = max(score, 300 + min(len(company_norm), len(key_norm)))

        if company_tokens and key_tokens:
            overlap = len(company_tokens & key_tokens)
            if overlap:
                subset_bonus = 20 if (company_tokens <= key_tokens or key_tokens <= company_tokens) else 0
                score = max(score, 120 + overlap * 30 + subset_bonus)

        if score > best_match_score:
            best_match_score = score
            best_match_domain = domain

    return best_match_domain if best_match_score >= 120 else None


def extract_company_from_role_text(role_text: str) -> str:
    role = (role_text or "").strip()
    if not role:
        return ""

    at_match = re.search(r"\bat\s+(.+)$", role, flags=re.IGNORECASE)
    if at_match:
        role = at_match.group(1).strip()

    role = re.split(r"\||\(|,|;|/", role)[0].strip()
    return role


def resolve_domain(raw_company: str, normalized_company: str, parsed_title: str, full_result_title: str):
    candidates = [
        raw_company,
        normalized_company,
        extract_company_from_role_text(parsed_title),
        full_result_title,
    ]

    for candidate in candidates:
        domain = lookup_domain(candidate)
        if domain:
            return domain

    return None


def clean_email_part(raw_part: str) -> str:
    normalized = (raw_part or "").replace("’", "'")
    cleaned = re.sub(r"[^a-zA-Z0-9\-']", "", normalized)
    cleaned = cleaned.replace("'", "")
    cleaned = cleaned.strip("-").lower()
    return cleaned


def generate_email(first, last, domain):
    if not domain:
        return "N/A"

    first_clean = clean_email_part(first)
    last_clean = clean_email_part(last)

    if not first_clean or not last_clean:
        return "N/A"

    return f"{first_clean}.{last_clean}@{domain.lower()}"


def resolve_logo_path() -> str | None:
    logo_candidates = [
        Path(__file__).with_name("Logo.png"),
        Path(__file__).with_name("Logo.jpg"),
        Path(__file__).with_name("Logo.jpeg"),
        Path(__file__).with_name("finance_recruiting_dashboard_logo.png"),
        Path(__file__).with_name("finance_recruiting_dashboard_logo.jpg"),
        Path(__file__).with_name("finance_recruiting_dashboard_logo.jpeg"),
        Path(__file__).with_name("logo.png"),
        Path(__file__).with_name("logo.jpg"),
        Path(__file__).with_name("logo.jpeg"),
    ]
    for logo_path in logo_candidates:
        if logo_path.exists():
            return str(logo_path)
    return None


def detect_seniority_level(title: str) -> str:
    title_lower = (title or "").lower()
    if re.search(r"\bmanaging director\b|\bmd\b", title_lower):
        return "Managing Director"
    if re.search(r"\bexecutive director\b", title_lower):
        return "Executive Director"
    if re.search(r"\bvice president\b|\bvp\b", title_lower):
        return "VP"
    if re.search(r"\bdirector\b", title_lower):
        return "Director"
    if re.search(r"\bassociate\b", title_lower):
        return "Associate"
    if re.search(r"\banalyst\b", title_lower):
        return "Analyst"
    return "Unknown"

# =====================================================
# Page Config
# =====================================================

st.set_page_config(page_title="Networking Generator", layout="wide")


def apply_theme():
    st.markdown(
        """
        <style>
        :root {
            --bb-black: #000000;
            --bb-black-soft: #0a0a0a;
            --bb-yellow: #fb8b1e;
            --bb-yellow-soft: #ffb84d;
            --bb-white: #ffffff;
            --bb-label: #b9c0cc;
            --bb-panel: #070707;
            --bb-panel-soft: #101010;
            --bb-border: #353535;
            --bb-text: #ffffff;
            --bb-text-soft: #e8e8e8;
        }

        .stApp {
            background:
                radial-gradient(circle at 90% 10%, rgba(251, 139, 30, 0.12), transparent 30%),
                radial-gradient(circle at 7% 12%, rgba(251, 139, 30, 0.07), transparent 28%),
                linear-gradient(180deg, var(--bb-black) 0%, var(--bb-black-soft) 100%);
            color: var(--bb-text);
        }

        div.block-container {
            max-width: 1780px;
            padding-top: 1.25rem;
            padding-bottom: 2.4rem;
            padding-left: 1.8rem;
            padding-right: 1.8rem;
        }

        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #000000 0%, #090909 100%);
            border-right: 2px solid rgba(53, 53, 53, 0.95);
        }

        section[data-testid="stSidebar"] * {
            color: var(--bb-white);
        }

        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] [data-baseweb="tag"] {
            font-size: 1.12rem !important;
            color: var(--bb-white) !important;
        }

        section[data-testid="stSidebar"] input,
        section[data-testid="stSidebar"] textarea,
        section[data-testid="stSidebar"] [data-baseweb="select"] > div {
            font-size: 1.08rem !important;
            color: var(--bb-white) !important;
            background: #0d0d0d !important;
            border-color: rgba(53, 53, 53, 0.95) !important;
        }

        .terminal-header {
            background: linear-gradient(112deg, #070707 0%, #111111 100%);
            border: 2px solid rgba(53, 53, 53, 0.95);
            border-left: 6px solid var(--bb-yellow);
            border-radius: 12px;
            padding: 1.35rem 1.45rem 1.2rem 1.45rem;
            margin-bottom: 1.15rem;
            box-shadow: 0 10px 22px rgba(0, 0, 0, 0.45);
        }

        .terminal-kicker {
            color: var(--bb-yellow);
            font-size: 0.78rem;
            letter-spacing: 0.14rem;
            text-transform: uppercase;
            font-weight: 650;
            margin-bottom: 0.25rem;
        }

        .terminal-title {
            margin: 0;
            font-size: 2.2rem;
            font-weight: 700;
            line-height: 1.25;
            color: var(--bb-white);
        }

        .terminal-subtitle {
            margin-top: 0.4rem;
            margin-bottom: 0;
            color: var(--bb-text-soft);
            font-size: 1.12rem;
        }

        div[data-testid="stMetric"] {
            background: linear-gradient(150deg, #080808 0%, #121212 100%);
            border: 2px solid rgba(53, 53, 53, 0.95);
            border-radius: 12px;
            padding: 1.2rem 1.25rem;
            min-height: 185px;
            box-shadow: 0 10px 18px rgba(0, 0, 0, 0.28);
        }

        [data-testid="stMetricLabel"] {
            color: var(--bb-label) !important;
            opacity: 1 !important;
            font-size: 2rem !important;
            font-weight: 790 !important;
            letter-spacing: 0.02em;
            text-shadow: 0 0 2px rgba(185, 192, 204, 0.2);
        }

        [data-testid="stMetricLabel"] * {
            color: var(--bb-label) !important;
            font-size: 2rem !important;
            font-weight: 790 !important;
        }

        div[data-testid="stMetricValue"] {
            color: var(--bb-white) !important;
            font-weight: 760 !important;
            font-size: 3.35rem !important;
        }

        div[data-testid="stMetricValue"] * {
            color: var(--bb-white) !important;
            font-size: 3.35rem !important;
            font-weight: 760 !important;
        }

        .stButton > button,
        .stDownloadButton > button {
            background: var(--bb-yellow);
            color: #000000;
            border: none;
            border-radius: 10px;
            font-weight: 650;
            padding: 0.72rem 1.05rem;
            min-height: 3.25rem;
            font-size: 1.12rem;
        }

        .stButton > button:hover,
        .stDownloadButton > button:hover {
            background: var(--bb-yellow-soft);
        }

        .stButton > button:focus,
        .stDownloadButton > button:focus {
            box-shadow: 0 0 0 0.2rem rgba(251, 139, 30, 0.35) !important;
        }

        div[data-baseweb="select"] > div,
        textarea,
        input {
            background: #0d0d0d !important;
            border-color: rgba(53, 53, 53, 0.95) !important;
            color: var(--bb-white) !important;
        }

        div[data-baseweb="select"] svg {
            fill: var(--bb-yellow);
        }

        .stTextArea textarea {
            min-height: 130px;
        }

        div[data-testid="stDataFrame"] {
            border: 2px solid rgba(53, 53, 53, 0.95);
            border-radius: 10px;
        }

        .stExpander {
            border: 1px solid rgba(53, 53, 53, 0.95) !important;
            border-radius: 10px;
            background: #0d0d0d;
        }

        .stAlert {
            border-radius: 10px;
        }

        .section-label {
            color: var(--bb-yellow);
            font-size: 1rem;
            letter-spacing: 0.08rem;
            text-transform: uppercase;
            font-weight: 600;
            margin-bottom: 0.35rem;
        }

        .logo-missing {
            text-align: center;
            color: var(--bb-white);
            font-size: 0.95rem;
            line-height: 1.4;
            padding: 0.85rem;
            border: 1px dashed rgba(53, 53, 53, 0.95);
            border-radius: 10px;
            width: 100%;
        }

        [data-testid="stCaptionContainer"] p {
            color: var(--bb-white) !important;
            font-size: 1.02rem !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_header():
    logo_path = resolve_logo_path()
    logo_col, header_col = st.columns([1, 7], gap="small")

    with logo_col:
        if logo_path:
            st.image(logo_path, width=180)
        else:
            st.markdown(
                """
                <div class="logo-missing">
                    Logo file not found.<br>
                    Put your logo in <code>hr_network_app/finance_recruiting_dashboard_logo.png</code>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with header_col:
        st.markdown(
            """
            <div class="terminal-header">
                <div class="terminal-kicker">Networking Terminal</div>
                <h1 class="terminal-title">Finance Recruiting Intelligence Dashboard</h1>
                <p class="terminal-subtitle">
                    Build targeted LinkedIn contact lists for internship and full-time outreach.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )


apply_theme()
render_header()

if "df" not in st.session_state:
    st.session_state.df = None

# =====================================================
# City Selection
# =====================================================

US_CITIES = [
    "New York, NY",
    "San Francisco, CA",
    "Los Angeles, CA",
    "Chicago, IL",
    "Boston, MA",
    "Seattle, WA",
    "Austin, TX",
    "Dallas, TX",
    "Houston, TX",
    "Atlanta, GA",
    "Miami, FL",
    "Tampa, FL",
    "Orlando, FL",
    "Charlotte, NC",
    "Raleigh, NC",
    "Nashville, TN",
    "Denver, CO",
    "Salt Lake City, UT",
    "Phoenix, AZ",
    "Scottsdale, AZ",
    "San Diego, CA",
    "San Jose, CA",
    "Palo Alto, CA",
    "Menlo Park, CA",
    "Irvine, CA",
    "Newport Beach, CA",
    "Washington, DC",
    "Baltimore, MD",
    "Philadelphia, PA",
    "Pittsburgh, PA",
    "Cleveland, OH",
    "Columbus, OH",
    "Cincinnati, OH",
    "Minneapolis, MN",
    "St. Louis, MO",
    "Kansas City, MO",
    "Detroit, MI",
    "Milwaukee, WI",
    "Indianapolis, IN",
    "Des Moines, IA",
    "Omaha, NE",
    "Portland, OR",
    "Las Vegas, NV",
    "Boise, ID",
    "Richmond, VA",
    "Norfolk, VA",
    "Jacksonville, FL",
    "Fort Lauderdale, FL",
    "West Palm Beach, FL",
    "Greenwich, CT",
    "Stamford, CT",
    "New Haven, CT",
    "Jersey City, NJ",
    "Newark, NJ",
    "Princeton, NJ",
    "Wilmington, DE"
]

HR_KEYWORDS = [
    "Campus Recruiter",
    "University Recruiting",
    "Early Careers",
    "Graduate Recruiting",
    "Talent Acquisition",
    "Recruiter",
    "HR",
    "Human Resources",
    "People Team",
]

FRONT_OFFICE_KEYWORDS = [
    "Investment Banking Analyst",
    "Investment Banking Summer Analyst",
    "Investment Banking Associate",
    "M&A Analyst",
    "Corporate Finance Analyst",
    "Capital Markets Analyst",
    "Equity Capital Markets Analyst",
    "Debt Capital Markets Analyst",
    "Leveraged Finance Analyst",
    "Corporate Banking Analyst",
    "Commercial Banking Analyst",
    "Global Markets Analyst",
    "Sales and Trading Analyst",
    "Sales Analyst",
    "Trading Analyst",
    "Research Analyst",
    "Research Associate",
    "Equity Research Analyst",
    "Equity Research Associate",
    "Credit Research Analyst",
    "Fixed Income Analyst",
    "Credit Analyst",
    "Trader",
    "Asset Management Analyst",
    "Portfolio Analyst",
    "Private Banking Analyst",
    "Wealth Management Analyst",
    "Risk Analyst",
    "Quantitative Analyst",
]

SENIORITY_QUERY_MAP = {
    "Analyst": "Analyst",
    "Associate": "Associate",
    "VP": '("Vice President" OR VP)',
    "Executive Director": '("Executive Director" OR ED)',
    "Director": "Director",
    "Managing Director": '("Managing Director" OR MD)',
}

FINANCE_RECRUITING_SCHOOLS = [
    "Arizona State University",
    "Arizona State University W. P. Carey School of Business",
    "Babson College",
    "Baruch College (CUNY)",
    "Boston College",
    "Boston College Carroll School of Management",
    "Boston University",
    "Boston University Questrom School of Business",
    "Brigham Young University",
    "Brigham Young University Marriott School of Business",
    "Carnegie Mellon University",
    "Carnegie Mellon Tepper School of Business",
    "Columbia University",
    "Columbia Business School",
    "Cornell University",
    "Cornell SC Johnson College of Business",
    "Dartmouth College",
    "Dartmouth Tuck School of Business",
    "Duke University",
    "Duke Fuqua School of Business",
    "Emory University",
    "Emory Goizueta Business School",
    "Fordham University",
    "Fordham Gabelli School of Business",
    "Georgetown University",
    "Georgetown McDonough School of Business",
    "Georgia Institute of Technology",
    "Georgia Tech Scheller College of Business",
    "Harvard University",
    "Harvard Business School",
    "Indiana University Bloomington",
    "Indiana University Kelley School of Business",
    "Massachusetts Institute of Technology",
    "MIT Sloan School of Management",
    "NYU",
    "New York University",
    "NYU Stern School of Business",
    "Northwestern University",
    "Northwestern Kellogg School of Management",
    "Ohio State University",
    "Ohio State Fisher College of Business",
    "Pennsylvania State University",
    "Penn State Smeal College of Business",
    "Princeton University",
    "Rice University",
    "Rice Jones Graduate School of Business",
    "Southern Methodist University",
    "SMU Cox School of Business",
    "Stanford University",
    "Stanford Graduate School of Business",
    "UC Berkeley",
    "University of California, Berkeley",
    "UC Berkeley Haas School of Business",
    "UCLA",
    "University of California, Los Angeles",
    "UCLA Anderson School of Management",
    "UChicago",
    "University of Chicago",
    "UChicago Booth School of Business",
    "University of Chicago Booth School of Business",
    "University of Michigan",
    "University of Michigan Ross School of Business",
    "UNC Chapel Hill",
    "University of North Carolina at Chapel Hill",
    "UNC Kenan-Flagler Business School",
    "University of Notre Dame",
    "Notre Dame Mendoza College of Business",
    "University of Pennsylvania",
    "UPenn",
    "University of Pennsylvania Wharton School",
    "USC",
    "University of Southern California",
    "USC Marshall School of Business",
    "UT Austin",
    "University of Texas at Austin",
    "UT Austin McCombs School of Business",
    "UVA",
    "University of Virginia",
    "University of Virginia Darden School of Business",
    "Vanderbilt University",
    "Vanderbilt Owen Graduate School of Management",
    "Villanova University",
    "Villanova School of Business",
    "Washington University in St. Louis",
    "WashU Olin Business School",
    "Yale University",
    "Yale School of Management",
]

with st.sidebar:
    st.markdown('<div class="section-label">Search Universe</div>', unsafe_allow_html=True)

    selected_cities = st.multiselect(
        "Target cities (United States)",
        US_CITIES,
        default=["New York, NY"],
    )

    selected_schools = st.multiselect(
        "Target Colleges / Universities",
        FINANCE_RECRUITING_SCHOOLS,
        default=[],
        help="Universities and business schools are listed as separate options.",
    )

    company_input = st.text_area(
        "Company list (one per line)",
        "Goldman Sachs\nMorgan Stanley\nJPMorgan\nBank of America\nBarclays\nUBS\nDeutsche Bank",
        height=170,
    )
    companies = [c.strip() for c in company_input.splitlines() if c.strip()]

    max_per_company = st.number_input(
        "Max contacts per company",
        min_value=1,
        max_value=100,
        value=10,
        step=1,
    )

    st.markdown('<div class="section-label">Role Targeting</div>', unsafe_allow_html=True)
    selected_hr_keywords = st.multiselect(
        "HR / Recruiting keywords",
        HR_KEYWORDS,
        default=[],
    )

    selected_front_keywords = st.multiselect(
        "Investment / Trading / Research keywords",
        FRONT_OFFICE_KEYWORDS,
        default=[],
    )

    selected_levels = st.multiselect(
        "Target seniority level",
        list(SENIORITY_QUERY_MAP.keys()),
        default=["Analyst", "Associate"],
        help="Searches each selected level separately and tags each result by level.",
    )

    custom_keywords = [
        k.strip()
        for k in st.text_area("Custom search keywords (optional)", height=90).splitlines()
        if k.strip()
    ]

final_keywords = list(dict.fromkeys(selected_hr_keywords + selected_front_keywords + custom_keywords))

row_1_col_1, row_1_col_2, row_1_col_3 = st.columns(3)
row_1_col_1.metric("Companies", len(companies))
row_1_col_2.metric("Cities", len(selected_cities))
row_1_col_3.metric("Schools", len(selected_schools))

row_2_col_1, row_2_col_2, row_2_col_3 = st.columns(3)
row_2_col_1.metric("Keywords", len(final_keywords))
row_2_col_2.metric("Seniority Levels", len(selected_levels))
row_2_col_3.metric("Capacity Target", f"{len(companies) * int(max_per_company):,}")

st.caption("Tip: choose fewer keywords if you want faster runs; choose more if you want broader coverage.")

# =====================================================
# Generate Contacts
# =====================================================

generate_clicked = st.button(
    "Generate Contacts",
    type="primary",
    use_container_width=True,
)

if generate_clicked:
    if not companies:
        st.warning("Please provide at least one company name.")
    elif not selected_cities:
        st.warning("Please select at least one target city.")
    elif not final_keywords:
        st.warning("Please add at least one keyword.")
    else:
        rows = []
        seen_people = set()
        completed_queries = 0
        level_filters = selected_levels if selected_levels else [""]
        school_filters = selected_schools if selected_schools else [""]
        total_queries = (
            len(companies)
            * len(selected_cities)
            * len(final_keywords)
            * len(level_filters)
            * len(school_filters)
        )
        progress = st.progress(0.0, text="Preparing search...")
        log_expander = st.expander("Live Search Log", expanded=False)

        with st.spinner("Searching via Google (SerpAPI)..."):
            for raw_company in companies:
                base_company = normalize_company_name(raw_company)
                count = 0

                for city in selected_cities:
                    if count >= max_per_company:
                        break

                    city_short = city.split(",")[0]

                    for keyword in final_keywords:
                        if count >= max_per_company:
                            break

                        for level_filter in level_filters:
                            if count >= max_per_company:
                                break

                            for school_filter in school_filters:
                                if count >= max_per_company:
                                    break

                                level_clause = f" {SENIORITY_QUERY_MAP[level_filter]}" if level_filter else ""
                                school_clause = f' "{school_filter}"' if school_filter else ""
                                query = f'site:linkedin.com/in {keyword}{level_clause} {raw_company} "{city_short}"{school_clause}'
                                with log_expander:
                                    st.write(f"QUERY: {query}")

                                for r in google_search(query):
                                    if count >= max_per_company:
                                        break

                                    raw_name, title = parse_title(r["title"])
                                    full_name, first, last = clean_full_name(raw_name)
                                    detected_level = detect_seniority_level(title)
                                    domain = resolve_domain(
                                        raw_company=raw_company,
                                        normalized_company=base_company,
                                        parsed_title=title,
                                        full_result_title=r.get("title", ""),
                                    )
                                    email = generate_email(first, last, domain)

                                    unique_key = (
                                        email.lower()
                                        if email != "N/A"
                                        else f"{first}|{last}|{raw_company}|{r['url']}".lower()
                                    )
                                    if unique_key in seen_people:
                                        continue

                                    seen_people.add(unique_key)

                                    rows.append({
                                        "Full Name": full_name,
                                        "First Name": first,
                                        "Last Name": last,
                                        "Title": title,
                                        "Company": raw_company.strip() if raw_company.strip() else base_company,
                                        "City": city,
                                        "School Target": school_filter,
                                        "Keyword": keyword,
                                        "Target Level": level_filter,
                                        "Detected Level": detected_level,
                                        "LinkedIn": r["url"],
                                        "Email": email,
                                    })

                                    count += 1

                                completed_queries += 1
                                ratio = completed_queries / total_queries if total_queries else 1.0
                                level_label = level_filter if level_filter else "All levels"
                                school_label = school_filter if school_filter else "All schools"
                                if len(school_label) > 22:
                                    school_label = school_label[:19] + "..."
                                progress.progress(
                                    min(ratio, 1.0),
                                    text=f"Scanning {base_company} | {city_short} | {level_label} | {school_label}",
                                )

                with log_expander:
                    st.write(f"DONE: {base_company} collected {count} contacts")

        progress.progress(1.0, text="Search complete")
        st.session_state.df = pd.DataFrame(rows)

# =====================================================
# Display & Download CSV
# =====================================================

if st.session_state.df is not None and not st.session_state.df.empty:
    df = st.session_state.df
    detected_level_buckets = 0
    if "Detected Level" in df.columns:
        detected_level_buckets = df[df["Detected Level"] != "Unknown"]["Detected Level"].nunique()

    out_col1, out_col2, out_col3, out_col4 = st.columns(4)
    out_col1.metric("Total Contacts", f"{len(df):,}")
    out_col2.metric("Unique Companies", df["Company"].nunique())
    out_col3.metric("Unique Cities", df["City"].nunique())
    out_col4.metric("Detected Level Buckets", detected_level_buckets)

    st.success(f"Generated {len(df)} contacts.")
    st.dataframe(df, use_container_width=True, height=680)

    csv_buffer = io.StringIO()
    df.to_csv(csv_buffer, index=False)

    st.download_button(
        "Download CSV",
        csv_buffer.getvalue(),
        "networking_targets.csv",
        "text/csv",
        use_container_width=True,
    )
elif st.session_state.df is not None and st.session_state.df.empty:
    st.warning("No contacts were generated in the last run. Try broader keywords or more cities.")
