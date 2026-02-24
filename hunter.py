# hunter.py

import requests
import streamlit as st

# ========================
# Hunter API Key
# ========================
HUNTER_API_KEY = st.secrets.get("e36edbc3e82c912ef1e1737f0e83cae18ad9245f", None)

if not HUNTER_API_KEY:
    raise RuntimeError("Hunter API key not found. Please set HUNTER_API_KEY in Streamlit secrets.")

BASE_URL = "https://api.hunter.io/v2"


# ========================
# 1️⃣ Find company domain (fallback)
# ========================
def find_domain_with_hunter(company_name: str) -> str | None:
    """
    Use Hunter Domain Search API to find a company's email domain
    """
    try:
        url = f"{BASE_URL}/domain-search"
        params = {
            "company": company_name,
            "api_key": HUNTER_API_KEY,
        }
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()

        if "data" in data and data["data"].get("domain"):
            return data["data"]["domain"]

    except Exception:
        pass

    return None


# ========================
# 2️⃣ Find email by name + domain
# ========================
def find_email_with_hunter(
    first_name: str,
    last_name: str,
    domain: str,
) -> tuple[str | None, str | None]:
    """
    Use Hunter Email Finder API
    Returns (email, confidence)
    """
    try:
        url = f"{BASE_URL}/email-finder"
        params = {
            "first_name": first_name,
            "last_name": last_name,
            "domain": domain,
            "api_key": HUNTER_API_KEY,
        }

        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()

        if "data" not in data:
            return None, None

        email = data["data"].get("email")
        confidence = data["data"].get("confidence")

        return email, confidence

    except Exception:
        return None, None