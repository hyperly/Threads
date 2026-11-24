from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.case import CaseElement, ReferenceCase
from app.models.publish import PublishTask

GRAPH_BASE_URL = "https://graph.threads.net"
PROFILE_FIELDS = "id,username,name,threads_profile_picture_url,threads_biography,is_verified"
DAILY_ACCOUNT_QUOTA = 50  # Architecture §3.6 internal safety cap (official is 250/24h)
CIRCUIT_BREAKER_HOURS = 2
TOKEN_REFRESH_THRESHOLD_DAYS = 3

# In-memory circuit breaker registry for P0 single-process monolith (Redis in P1)
_ACCOUNT_CIRCUIT_OPEN_UNTIL: dict[str, datetime] = {}


def reset_circuit_breakers() -> None:
    _ACCOUNT_CIRCUIT_OPEN_UNTIL.clear()


def _raise_safe_graph_error(resp: httpx.Response) -> None:
    if resp.is_success:
        return
    if resp.status_code == 429:
        resp.raise_for_status()
    try:
        err = resp.json().get("error", {})
        msg = err.get("message") or resp.text[:200]
        code = err.get("code")
        subcode = err.get("error_subcode")
        raise RuntimeError(f"Threads Graph API HTTP {resp.status_code} (code={code}, subcode={subcode}): {msg}")
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError(f"Threads Graph API HTTP {resp.status_code}: {resp.text[:200]}")


def verify_threads_profile(
    access_token: str,
    *,
    http_client: httpx.Client | None = None,
) -> dict:
    """Reference: 原型验证/threads_tester_analyzer.py -> GET /v1.0/me."""

    client = http_client or httpx.Client(timeout=20.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/v1.0/me",
            params={"fields": PROFILE_FIELDS, "access_token": access_token},
        )
        _raise_safe_graph_error(resp)
        return resp.json()
    finally:
        if close_after:
            client.close()


def fetch_threads_recent_posts(
    access_token: str,
    *,
    limit: int = 5,
    http_client: httpx.Client | None = None,
) -> list[dict]:
    """Reference: 原型验证/threads_tester_analyzer.py -> GET /v1.0/me/threads."""

    client = http_client or httpx.Client(timeout=20.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/v1.0/me/threads",
            params={
                "fields": "id,media_type,permalink,username,text,timestamp",
                "limit": limit,
                "access_token": access_token,
            },
        )
        _raise_safe_graph_error(resp)
        return list(resp.json().get("data", []))
    finally:
        if close_after:
            client.close()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _check_account_rate_limit(db: Session, account_id: str, now: datetime) -> None:
    open_until = _ACCOUNT_CIRCUIT_OPEN_UNTIL.get(account_id)
    if open_until is not None and now < open_until:
        raise RuntimeError(f"账号 {account_id} 处于 429 熔断期，暂停发布直至 {open_until.isoformat()}")

    cutoff = now - timedelta(hours=24)
    published_last_24h = (
        db.scalar(
            select(func.count(PublishTask.id)).where(
                PublishTask.account_id == account_id,
                PublishTask.status == "PUBLISHED",
                PublishTask.published_at >= cutoff,
            )
        )
        or 0
    )
    if published_last_24h >= DAILY_ACCOUNT_QUOTA:
        raise RuntimeError(f"账号 {account_id} 已达 24 小时内部发布配额上限 ({published_last_24h}/{DAILY_ACCOUNT_QUOTA})")


def refresh_token_if_needed(
    db: Session,
    account: Account,
    *,
    now: datetime,
    dry_run: bool,
    http_client: httpx.Client | None = None,
) -> bool:
    """Architecture §3.6 step 1: Auto-refresh long-lived token if < 3 days remaining."""

    expires_at = _as_utc(account.oauth_token_expires_at)
    if expires_at - now >= timedelta(days=TOKEN_REFRESH_THRESHOLD_DAYS):
        return False

    if dry_run:
        account.oauth_access_token = f"refreshed_dry_token_{uuid.uuid4().hex[:8]}"
        account.oauth_token_expires_at = now + timedelta(days=60)
        db.flush()
        return True

    client = http_client or httpx.Client(timeout=15.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/refresh_access_token",
            params={"grant_type": "th_refresh_token", "access_token": account.oauth_access_token},
        )
        resp.raise_for_status()
        data = resp.json()
        account.oauth_access_token = data["access_token"]
        expires_in = int(data.get("expires_in", 60 * 86400))
        account.oauth_token_expires_at = now + timedelta(seconds=expires_in)
        db.flush()
        return True
    finally:
        if close_after:
            client.close()


def _record_usage_counts_cl19(db: Session, candidate: Candidate, now: datetime) -> None:
    """PRD-v3 CL-19: Only increment case & element usage counts upon actual publication."""

    refs = list(candidate.references_data or [])
    touched_case_ids: set[str] = set()
    for r in refs:
        eid = r.get("element_id")
        if eid:
            elem = db.get(CaseElement, eid)
            if elem is not None:
                elem.use_count += 1
                elem.last_used_at = now
                touched_case_ids.add(elem.case_id)
        cid = r.get("case_id")
        if cid:
            touched_case_ids.add(cid)

    for cid in touched_case_ids:
        case_obj = db.get(ReferenceCase, cid)
        if case_obj is not None:
            case_obj.usage_count += 1
            case_obj.last_used_at = now


def execute_publish_task(
    db: Session,
    task_id: str,
    *,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
    now: datetime | None = None,
) -> PublishTask:
    """Execute Threads Official Graph API two-step publish lifecycle (Architecture §3.6)."""

    now = now or datetime.now(timezone.utc)
    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run

    task = db.get(PublishTask, task_id)
    if task is None:
        raise KeyError(f"PublishTask '{task_id}' not found")

    cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
    if cand is None:
        raise ValueError("关联 Candidate 不存在")
    if cand.review_status != "APPROVED":
        raise ValueError(f"Candidate 当前状态为 '{cand.review_status}'，仅 APPROVED 状态允许发布")
    if len(cand.body) > 500:
        raise ValueError("PUB-1 阻断：正文超过 Threads 官方 500 字符上限")

    account = db.get(Account, task.account_id) if task.account_id else None
    if account is None:
        raise ValueError("关联 Threads Account 不存在")

    try:
        _check_account_rate_limit(db, account.id, now)
        refresh_token_if_needed(db, account, now=now, dry_run=use_dry_run, http_client=http_client)

        task.status = "CREATING_CONTAINER"
        db.flush()

        if use_dry_run:
            container_id = f"dry_container_{uuid.uuid4().hex[:10]}"
            post_id = f"dry_post_{uuid.uuid4().hex[:10]}"
        else:
            container_id, post_id = _publish_via_graph_api(account, cand, http_client=http_client)

        task.threads_container_id = container_id
        task.threads_post_id = post_id
        task.status = "PUBLISHED"
        task.published_at = now
        task.error_message = None

        _record_usage_counts_cl19(db, cand, now)
        db.commit()
        db.refresh(task)
        return task
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            _ACCOUNT_CIRCUIT_OPEN_UNTIL[account.id] = now + timedelta(hours=CIRCUIT_BREAKER_HOURS)
            task.error_message = f"429 Too Many Requests: 账号已触发 {CIRCUIT_BREAKER_HOURS} 小时熔断"
        else:
            task.error_message = f"Threads API HTTP {exc.response.status_code}: {exc.response.text[:300]}"
        task.status = "FAILED"
        db.commit()
        db.refresh(task)
        return task
    except Exception as exc:
        task.status = "FAILED"
        task.error_message = str(exc)
        db.commit()
        db.refresh(task)
        return task


def _publish_via_graph_api(
    account: Account,
    cand: Candidate,
    *,
    http_client: httpx.Client | None = None,
) -> tuple[str, str]:
    client = http_client or httpx.Client(timeout=45.0)
    close_after = http_client is None
    try:
        # Step 2: Create media/text container
        media_type = "IMAGE" if (cand.rendered_asset_url and cand.rendered_asset_url.startswith("http")) else "TEXT"
        payload: dict[str, str] = {
            "media_type": media_type,
            "text": cand.body,
            "access_token": account.oauth_access_token,
        }
        if media_type == "IMAGE" and cand.rendered_asset_url:
            payload["image_url"] = cand.rendered_asset_url

        create_resp = client.post(f"{GRAPH_BASE_URL}/v1.0/me/threads", data=payload)
        _raise_safe_graph_error(create_resp)
        container_id = str(create_resp.json()["id"])

        # Step 3: Poll container status until FINISHED
        for _ in range(5):
            status_resp = client.get(
                f"{GRAPH_BASE_URL}/v1.0/{container_id}",
                params={"fields": "status", "access_token": account.oauth_access_token},
            )
            _raise_safe_graph_error(status_resp)
            st = status_resp.json().get("status", "FINISHED")
            if st == "FINISHED":
                break
            if st == "ERROR":
                raise RuntimeError(f"Threads container {container_id} failed processing")
            time.sleep(0.5)

        # Step 4: Publish container
        pub_resp = client.post(
            f"{GRAPH_BASE_URL}/v1.0/me/threads_publish",
            data={"creation_id": container_id, "access_token": account.oauth_access_token},
        )
        _raise_safe_graph_error(pub_resp)
        post_id = str(pub_resp.json()["id"])
        return container_id, post_id
    finally:
        if close_after:
            client.close()
