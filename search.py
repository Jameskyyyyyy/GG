# search.py
import requests

# 🔑 API Key
SERPAPI_KEY = "a86d8cd546455b2b51e7c04ef54731f88d74236ebef35fc41b49b12250c5c22b"

def google_search(query, num=10):
    """
    Use SerpAPI to perform Google search.
    Returns LinkedIn profile results only.
    """
    url = "https://serpapi.com/search.json"
    params = {
        "engine": "google",
        "q": query,
        "num": num,
        "api_key": SERPAPI_KEY
    }

    response = requests.get(url, params=params)
    data = response.json()

    results = []
    for r in data.get("organic_results", []):
        link = r.get("link", "")
        title = r.get("title", "")
        if "linkedin.com/in" in link:
            results.append({
                "title": title,
                "url": link
            })

    return results