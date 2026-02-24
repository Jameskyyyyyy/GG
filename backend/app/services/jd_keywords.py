from __future__ import annotations

import re
from collections import Counter

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "will", "your", "you", "our",
    "are", "have", "has", "job", "role", "team", "work", "working", "candidate", "position",
    "years", "year", "experience", "preferred", "including", "skills", "ability", "strong",
    "knowledge", "business", "finance", "financial", "support", "develop", "across", "within",
    "must", "required", "plus", "using", "use", "responsibilities", "qualifications",
}

# Bias toward recruiting-relevant tokens/phrases for downstream contact search.
WHITELIST_TERMS = {
    "investment banking", "equity research", "fixed income", "credit research", "sales trading",
    "sales and trading", "capital markets", "debt capital markets", "equity capital markets",
    "leveraged finance", "corporate banking", "asset management", "portfolio management",
    "risk management", "quantitative", "derivatives", "structured products", "python", "sql",
    "excel", "valuation", "financial modeling", "markets", "trading", "analyst", "associate",
}


def extract_keywords_from_jd(jd_text: str | None, min_count: int = 5, max_count: int = 15) -> list[str]:
    text = (jd_text or "").strip()
    if not text:
        return []

    lowered = text.lower()
    keywords: list[str] = []

    for phrase in sorted(WHITELIST_TERMS, key=len, reverse=True):
        if phrase in lowered:
            keywords.append(phrase.title())

    tokens = re.findall(r"[A-Za-z][A-Za-z&\-/]+", text)
    normalized_tokens = []
    for token in tokens:
        t = token.lower().strip("-_/&")
        if len(t) < 3 or t in STOPWORDS:
            continue
        normalized_tokens.append(t)

    counter = Counter(normalized_tokens)
    for token, _ in counter.most_common(30):
        pretty = token.replace("sql", "SQL").replace("api", "API")
        if pretty.lower() not in {k.lower() for k in keywords}:
            keywords.append(pretty.title() if pretty.islower() else pretty)
        if len(keywords) >= max_count:
            break

    if len(keywords) < min_count:
        defaults = ["Analyst", "Associate", "Markets", "Research", "Trading"]
        for d in defaults:
            if d.lower() not in {k.lower() for k in keywords}:
                keywords.append(d)
            if len(keywords) >= min_count:
                break

    return keywords[:max_count]
