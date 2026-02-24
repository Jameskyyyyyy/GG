from __future__ import annotations

import hashlib
from datetime import datetime


def utcnow() -> datetime:
    return datetime.utcnow()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
