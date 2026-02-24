from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, time, timedelta
from typing import Iterable

DEFAULT_WINDOWS = [
    {"weekdays": [0, 1, 2, 3, 4], "start": "09:30", "end": "11:30"},
    {"weekdays": [0, 1, 2, 3, 4], "start": "14:00", "end": "17:00"},
]


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(hour=int(hour), minute=int(minute))


def in_window(dt: datetime, windows: list[dict]) -> bool:
    for win in windows:
        if dt.weekday() not in win["weekdays"]:
            continue
        if parse_hhmm(win["start"]) <= dt.time() <= parse_hhmm(win["end"]):
            return True
    return False


def next_window_start(dt: datetime, windows: list[dict]) -> datetime:
    candidate = dt.replace(second=0, microsecond=0)
    for _ in range(14 * 24 * 60):
        if in_window(candidate, windows):
            return candidate
        candidate += timedelta(minutes=1)
    return dt


def build_windows(windows_in: list[dict] | None) -> list[dict]:
    if not windows_in:
        return DEFAULT_WINDOWS.copy()
    normalized = []
    for w in windows_in:
        normalized.append(
            {
                "weekdays": list(w.get("weekdays") or [0, 1, 2, 3, 4]),
                "start": w.get("start") or "09:30",
                "end": w.get("end") or "17:00",
            }
        )
    return normalized or DEFAULT_WINDOWS.copy()


def schedule_send_times(
    *,
    count: int,
    start_datetime: datetime,
    windows: list[dict] | None,
    daily_cap: int,
    hourly_cap: int,
    random_delay_min_seconds: int,
    random_delay_max_seconds: int,
    seed: int = 42,
) -> list[datetime]:
    if count <= 0:
        return []

    random.seed(seed)
    win = build_windows(windows)
    current = next_window_start(start_datetime, win)

    per_day = defaultdict(int)
    per_hour = defaultdict(int)
    scheduled: list[datetime] = []

    while len(scheduled) < count:
        current = next_window_start(current, win)
        day_key = current.strftime("%Y-%m-%d")
        hour_key = current.strftime("%Y-%m-%d %H")

        if per_day[day_key] >= daily_cap or per_hour[hour_key] >= hourly_cap:
            current = current + timedelta(minutes=1)
            continue

        scheduled.append(current)
        per_day[day_key] += 1
        per_hour[hour_key] += 1

        delay = random.randint(random_delay_min_seconds, random_delay_max_seconds)
        current = current + timedelta(seconds=delay)

    return scheduled
