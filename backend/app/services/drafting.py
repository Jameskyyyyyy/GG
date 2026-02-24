from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import re

from jinja2 import Template


TEMPLATES = {
    "template_a": {
        "subject": Template("Quick {{ job_name }} question at {{ company }}"),
        "body": Template(
            """Hi {{ first_name }},

I hope you are doing well. I came across the {{ job_name }} role at {{ company }} and wanted to reach out because your background as a {{ title }} stood out to me.
{% if common_ground %}
{{ common_ground_text }}
{% endif %}
I am currently {{ user_profile_sentence }} and I am very interested in learning more about the team and what you look for in candidates for roles like this.

If you would be open to it, I would really appreciate a brief conversation when convenient.

Thank you for your time.

Best regards,
{{ sender_name }}
"""
        ),
    },
    "template_b": {
        "subject": Template("{{ first_name }}, would appreciate your perspective on {{ company }} {{ job_name }}"),
        "body": Template(
            """Hi {{ first_name }},

I’m reaching out because I’m applying to the {{ job_name }} opportunity at {{ company }}, and I noticed your experience as {{ title }}.
{% if common_ground %}
{{ common_ground_text }}
{% endif %}
{{ user_profile_sentence_cap }}.

I would be grateful for any quick advice on how to position myself for the role, and I’m happy to work around your schedule.

Thanks in advance,
{{ sender_name }}
"""
        ),
    },
}


@dataclass
class DraftContext:
    contact: Any
    job_context: Any
    user_profile_text: str | None
    template_id: str
    tone: str
    use_common_ground: bool


SAFE_UNKNOWN = "your current role"
HANDLEBARS_PATTERN = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")


def _safe(value: str | None, fallback: str) -> str:
    return (value or "").strip() or fallback


def build_common_ground(contact: Any, job_context: Any, source_tag: str | None, user_profile_text: str | None, use_common_ground: bool = True) -> list[str]:
    if not use_common_ground:
        return []

    bullets: list[str] = []
    city = (getattr(contact, "city", None) or "").strip()
    school = (getattr(contact, "school", None) or "").strip()
    title = (getattr(contact, "title", None) or "").strip()
    company = (getattr(contact, "company", None) or "").strip() or (getattr(job_context, "company", None) or "").strip()
    job_name = (getattr(job_context, "job_name", None) or "").strip()

    if city:
        bullets.append(f"Noticed you're based in {city} — I'm actively targeting roles in that market.")
    if school:
        bullets.append(f"Saw a {school} connection, which made me especially interested in reaching out.")
    if title and company:
        bullets.append(f"Your work as {title} at {company} is directly relevant to the {job_name or 'role'} I’m pursuing.")
    elif title:
        bullets.append(f"Your background as {title} is directly relevant to the role I’m pursuing.")
    if source_tag:
        bullets.append(f"I found your profile while researching {source_tag}-related backgrounds for this opportunity.")

    if user_profile_text:
        up = user_profile_text.strip()
        if up:
            bullets.append(f"My background ({up}) overlaps with the areas I’m hoping to learn more about.")

    deduped: list[str] = []
    seen = set()
    for bullet in bullets:
        if bullet in seen:
            continue
        seen.add(bullet)
        deduped.append(bullet)
    return deduped[:3]


def render_common_ground_text(bullets: list[str]) -> str:
    if not bullets:
        return ""
    lines = [f"- {b}" for b in bullets]
    return "A couple reasons I thought to reach out:\n" + "\n".join(lines) + "\n"


def render_handlebars_like_template(template_text: str, values: dict[str, Any]) -> str:
    def repl(match: re.Match[str]) -> str:
        key = (match.group(1) or "").strip()
        lookup_keys = [key, key.lower(), key.replace(" ", "_"), key.replace(" ", "").lower()]
        for lk in lookup_keys:
            if lk in values:
                return str(values.get(lk) or "")
        return ""

    return HANDLEBARS_PATTERN.sub(repl, template_text)


def generate_draft(
    contact: Any,
    job_context: Any,
    *,
    template_id: str,
    tone: str,
    user_profile_text: str | None,
    use_common_ground: bool,
    sender_name: str = "Your Name",
    custom_template_subject: str | None = None,
    custom_template_body: str | None = None,
) -> dict[str, Any]:
    use_custom_template = bool((custom_template_subject or "").strip() and (custom_template_body or "").strip())
    template_id = template_id if template_id in TEMPLATES else "template_a"
    if use_custom_template:
        templates = {
            "subject": (custom_template_subject or "").strip(),
            "body": (custom_template_body or "").strip(),
        }
        resolved_template_id = "custom_upload"
    else:
        templates = TEMPLATES[template_id]
        resolved_template_id = template_id

    source_tag = getattr(contact, "source_tag", None)
    common_ground = build_common_ground(contact, job_context, source_tag, user_profile_text, use_common_ground)
    common_ground_text = render_common_ground_text(common_ground)

    profile_text = (user_profile_text or "").strip()
    if tone == "casual":
        user_profile_sentence = profile_text or "a candidate exploring this opportunity"
    else:
        user_profile_sentence = profile_text or "a candidate preparing my application for this role"

    context = {
        "first_name": _safe(getattr(contact, "first_name", None), "there"),
        "last_name": _safe(getattr(contact, "last_name", None), ""),
        "full_name": _safe(getattr(contact, "full_name", None), "there"),
        "title": _safe(getattr(contact, "title", None), SAFE_UNKNOWN),
        "company": _safe(getattr(contact, "company", None), _safe(getattr(job_context, "company", None), "your firm")),
        "job_name": _safe(getattr(job_context, "job_name", None), "this role"),
        "common_ground": common_ground,
        "common_ground_text": common_ground_text,
        "user_profile_sentence": user_profile_sentence,
        "user_profile_sentence_cap": user_profile_sentence[:1].upper() + user_profile_sentence[1:] if user_profile_sentence else "I am preparing my application",
        "sender_name": sender_name,
    }

    if use_custom_template:
        handlebars_values = {
            **context,
            "First Name": context["first_name"],
            "Last Name": context["last_name"],
            "Name": context["full_name"],
            "Company": context["company"],
            "Title": context["title"],
            "Job Name": context["job_name"],
            "Common Ground": common_ground_text.strip(),
            "User Profile": user_profile_sentence,
            "user_profile": user_profile_sentence,
            "common_ground_text": common_ground_text,
        }
        subject = render_handlebars_like_template(str(templates["subject"]), handlebars_values).strip()
        body = render_handlebars_like_template(str(templates["body"]), handlebars_values).strip()
    else:
        subject = templates["subject"].render(**context).strip()
        body = templates["body"].render(**context).strip()
    return {
        "subject": subject,
        "body": body,
        "common_ground": common_ground,
        "template_id": resolved_template_id,
        "tone": tone,
    }
