from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import db_session  # noqa: E402
from backend.app.services.queue_worker import process_due_send_jobs  # noqa: E402


if __name__ == "__main__":
    with db_session() as db:
        result = process_due_send_jobs(db)
    print(result)
