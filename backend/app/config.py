from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except Exception:  # noqa: BLE001
    load_dotenv = None  # type: ignore[assignment]


PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORAGE_ROOT = PROJECT_ROOT / "storage"
RESUME_STORAGE = STORAGE_ROOT / "resumes"
OUTBOX_STORAGE = STORAGE_ROOT / "outbox"

for path in (STORAGE_ROOT, RESUME_STORAGE, OUTBOX_STORAGE):
    path.mkdir(parents=True, exist_ok=True)

if load_dotenv is not None:
    load_dotenv(PROJECT_ROOT / ".env")


@dataclass
class Settings:
    app_name: str = "Recruiting Outreach Platform API"
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(PROJECT_ROOT / 'app.db').as_posix()}",
    )
    serpapi_key: str = os.getenv("SERPAPI_KEY", "")
    default_user_email: str = os.getenv("DEFAULT_USER_EMAIL", "demo@local")
    file_storage_root: str = str(STORAGE_ROOT)
    resume_storage_path: str = str(RESUME_STORAGE)
    outbox_storage_path: str = str(OUTBOX_STORAGE)
    cors_origins: list[str] = None  # type: ignore[assignment]
    simulate_email_send: bool = os.getenv("SIMULATE_EMAIL_SEND", "true").lower() in {"1", "true", "yes"}
    google_oauth_client_id: str = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")
    google_oauth_client_secret: str = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "")
    google_oauth_redirect_uri: str = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "")
    google_oauth_scope: str = os.getenv("GOOGLE_OAUTH_SCOPE", "https://www.googleapis.com/auth/gmail.send")
    google_oauth_state_secret: str = os.getenv("GOOGLE_OAUTH_STATE_SECRET", "dev-google-state-secret")

    def __post_init__(self) -> None:
        if self.cors_origins is None:
            env = os.getenv("CORS_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501")
            self.cors_origins = [item.strip() for item in env.split(",") if item.strip()]


settings = Settings()
