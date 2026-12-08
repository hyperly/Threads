"""Platform-level control plane helpers: Global Publish Kill Switch & Feature Flags (§2.12)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.platform import PlatformSetting

KILL_SWITCH_KEY = "global_publish_kill_switch"
FEATURE_FLAGS_KEY = "feature_flags"

DEFAULT_FEATURE_FLAGS: dict[str, bool] = {
    "async_generation": True,
    "byok_llm": True,
    "stripe_billing": True,
    "enterprise_byo_meta_app": True,
    "four_eyes_review": True,
}


def get_global_publish_kill_switch(db: Session) -> dict[str, Any]:
    row = db.get(PlatformSetting, KILL_SWITCH_KEY)
    if row is None or not isinstance(row.value, dict):
        return {"enabled": False, "reason": "", "updated_by": "system", "updated_at": None}
    return {
        "enabled": bool(row.value.get("enabled", False)),
        "reason": str(row.value.get("reason") or ""),
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def is_global_publish_kill_switch_enabled(db: Session) -> tuple[bool, str]:
    st = get_global_publish_kill_switch(db)
    return bool(st["enabled"]), str(st["reason"] or "")


def set_global_publish_kill_switch(
    db: Session,
    *,
    enabled: bool,
    reason: str = "",
    updated_by: str = "platform-admin",
) -> dict[str, Any]:
    row = db.get(PlatformSetting, KILL_SWITCH_KEY)
    now = datetime.now(timezone.utc)
    val = {"enabled": bool(enabled), "reason": reason.strip()}
    if row is None:
        row = PlatformSetting(key=KILL_SWITCH_KEY, value=val, updated_by=updated_by, updated_at=now)
        db.add(row)
    else:
        row.value = val
        row.updated_by = updated_by
        row.updated_at = now
    db.commit()
    db.refresh(row)
    return get_global_publish_kill_switch(db)


def get_feature_flags(db: Session) -> dict[str, bool]:
    row = db.get(PlatformSetting, FEATURE_FLAGS_KEY)
    merged = dict(DEFAULT_FEATURE_FLAGS)
    if row is not None and isinstance(row.value, dict):
        for k, v in row.value.items():
            merged[str(k)] = bool(v)
    return merged


def set_feature_flags(db: Session, *, flags: dict[str, bool], updated_by: str = "platform-admin") -> dict[str, bool]:
    row = db.get(PlatformSetting, FEATURE_FLAGS_KEY)
    now = datetime.now(timezone.utc)
    current = get_feature_flags(db)
    for k, v in flags.items():
        current[str(k)] = bool(v)
    if row is None:
        row = PlatformSetting(key=FEATURE_FLAGS_KEY, value=current, updated_by=updated_by, updated_at=now)
        db.add(row)
    else:
        row.value = current
        row.updated_by = updated_by
        row.updated_at = now
    db.commit()
    return get_feature_flags(db)
