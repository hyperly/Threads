"""Shared timezone-aware slot recommendation helper (used by manual scheduling and daily-life autopilot)."""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, DEFAULT_SCHEDULE_CONFIG
from app.models.publish import PublishTask


def safe_zone(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo((tz_name or "America/New_York").strip())
    except Exception:
        return ZoneInfo("America/New_York")


def parse_hhmm(val: str, fallback: tuple[int, int]) -> time:
    try:
        h, m = str(val).strip().split(":")
        return time(int(h), int(m))
    except Exception:
        return time(fallback[0], fallback[1])


def recommend_account_slot(
    db: Session,
    account: Account,
    *,
    target_date: date | None = None,
    min_gap_minutes: int = 120,
    now_utc: datetime | None = None,
) -> dict:
    """Recommend next available publish slot in account local timezone, avoiding collisions with
    AWAITING_APPROVAL, SCHEDULED, and PUBLISHED tasks."""
    tz_name = (account.timezone or "America/New_York").strip()
    tz = safe_zone(tz_name)
    cfg = {**DEFAULT_SCHEDULE_CONFIG, **(account.schedule_config or {})}
    posts_per_day = max(1, int(cfg.get("posts_per_day", 1)))
    win_start_str = str(cfg.get("window_start", "19:00"))
    win_end_str = str(cfg.get("window_end", "21:00"))
    randomize = bool(cfg.get("randomize_in_window", True))

    win_start_t = parse_hhmm(win_start_str, (19, 0))
    win_end_t = parse_hhmm(win_end_str, (21, 0))

    now_utc = now_utc or datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tz)
    scan_start_date = target_date or now_local.date()

    existing = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.account_id == account.id,
                PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "RETRY_WAIT", "PUBLISHED")),
                PublishTask.scheduled_at >= now_utc - timedelta(days=2),
            )
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    existing_local = [
        (
            t.scheduled_at.replace(tzinfo=timezone.utc)
            if t.scheduled_at.tzinfo is None
            else t.scheduled_at.astimezone(timezone.utc)
        ).astimezone(tz)
        for t in existing
    ]

    chosen_local: datetime | None = None
    offset_mins = 0
    for day_offset in range(14):
        cand_date = scan_start_date + timedelta(days=day_offset)
        day_tasks = [dt for dt in existing_local if dt.date() == cand_date]
        if len(day_tasks) >= posts_per_day:
            continue

        win_start_dt = datetime.combine(cand_date, win_start_t, tzinfo=tz)
        win_end_dt = datetime.combine(cand_date, win_end_t, tzinfo=tz)
        if win_end_dt <= win_start_dt:
            win_end_dt = win_start_dt + timedelta(hours=2)

        if cand_date == now_local.date():
            if now_local >= win_end_dt - timedelta(minutes=10):
                continue
            effective_start = max(win_start_dt, now_local + timedelta(minutes=10))
        elif cand_date < now_local.date():
            continue
        else:
            effective_start = win_start_dt

        # Respect min_gap_minutes against existing tasks on the same day
        if day_tasks:
            latest_prev = max(day_tasks)
            effective_start = max(effective_start, latest_prev + timedelta(minutes=min_gap_minutes))
            if effective_start >= win_end_dt:
                continue

        span_mins = max(0, int((win_end_dt - effective_start).total_seconds() // 60))
        offset_mins = random.randint(1, span_mins) if (randomize and span_mins >= 1) else 0
        chosen_local = (effective_start + timedelta(minutes=offset_mins)).replace(second=0, microsecond=0)
        break

    if chosen_local is None:
        fallback_date = scan_start_date + timedelta(days=14)
        offset_mins = random.randint(1, 59) if randomize else 0
        chosen_local = datetime.combine(fallback_date, win_start_t, tzinfo=tz) + timedelta(minutes=offset_mins)

    recommended_utc = chosen_local.astimezone(timezone.utc)
    tz_abbr = chosen_local.tzname() or tz_name
    slot_key = f"{account.id}:{chosen_local.date().isoformat()}:0"
    return {
        "account_id": account.id,
        "recommended_at": recommended_utc.isoformat(),
        "recommended_dt": recommended_utc,
        "local_date": chosen_local.date().isoformat(),
        "local_display": f"{chosen_local.strftime('%Y-%m-%d %H:%M')} {tz_abbr}",
        "timezone": tz_name,
        "window_label": f"{win_start_str}–{win_end_str}",
        "posts_per_day": posts_per_day,
        "jitter_minutes": offset_mins,
        "min_gap_minutes": min_gap_minutes,
        "slot_key": slot_key,
    }
