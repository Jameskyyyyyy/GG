from __future__ import annotations

from typing import Any

import requests


class APIClient:
    def __init__(self, base_url: str):
        self.base_url = (base_url or "http://127.0.0.1:8000").rstrip("/")

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = f"{self.base_url}{path}"
        try:
            resp = requests.request(method, url, timeout=120, **kwargs)
        except requests.RequestException as exc:  # noqa: BLE001
            raise RuntimeError(f"Request failed: {exc}") from exc

        if resp.status_code >= 400:
            detail = None
            try:
                data = resp.json()
                detail = data.get("detail") if isinstance(data, dict) else data
            except Exception:  # noqa: BLE001
                detail = resp.text
            raise RuntimeError(f"API {resp.status_code}: {detail}")

        if not resp.content:
            return None
        content_type = resp.headers.get("content-type", "")
        if "application/json" in content_type:
            return resp.json()
        return resp.text

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def create_job_context(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/job_contexts", json=payload)

    def create_campaign(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/campaigns", json=payload)

    def get_campaign(self, campaign_id: str, include_lists: bool = True) -> dict[str, Any]:
        return self._request("GET", f"/campaigns/{campaign_id}", params={"include_lists": str(include_lists).lower()})

    def list_contacts(self, campaign_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/campaigns/{campaign_id}/contacts")

    def generate_contacts(self, campaign_id: str, filters: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/generate_contacts", json=filters)

    def select_contacts(self, campaign_id: str, contact_ids: list[str], selected: bool) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/campaigns/{campaign_id}/select_contacts",
            json={"contact_ids": contact_ids, "selected": selected},
        )

    def upload_resume(self, user_email: str, file_name: str, file_bytes: bytes, mime_type: str) -> dict[str, Any]:
        files = {"file": (file_name, file_bytes, mime_type or "application/octet-stream")}
        data = {"user_email": user_email}
        return self._request("POST", "/resumes/upload", data=data, files=files)

    def generate_drafts(self, campaign_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/drafts/generate", json=payload)

    def list_drafts(self, campaign_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/campaigns/{campaign_id}/drafts")

    def update_draft(self, draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/drafts/{draft_id}", json=payload)

    def approve_drafts(self, draft_ids: list[str]) -> dict[str, Any]:
        return self._request("POST", "/drafts/approve", json={"draft_ids": draft_ids, "approve_all": False})

    def schedule_send(self, campaign_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/schedule_send", json=payload)

    def pause_campaign(self, campaign_id: str) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/pause")

    def resume_campaign(self, campaign_id: str) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/resume")

    def cancel_campaign(self, campaign_id: str) -> dict[str, Any]:
        return self._request("POST", f"/campaigns/{campaign_id}/cancel")

    def campaign_logs(self, campaign_id: str) -> dict[str, Any]:
        return self._request("GET", f"/campaigns/{campaign_id}/logs")

    def campaign_dashboard(self, campaign_id: str) -> dict[str, Any]:
        return self._request("GET", f"/campaigns/{campaign_id}/dashboard")

    def run_worker_once(self, limit: int = 50) -> dict[str, Any]:
        return self._request("POST", "/workers/process_due_jobs", params={"limit": limit})
