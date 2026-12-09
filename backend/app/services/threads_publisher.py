from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.coordination import coordination
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.case import CaseElement, CaseUsageLog, ReferenceCase
from app.models.jobs import AsyncJob, OutboxEvent
from app.models.publish import PublishTask
from app.services.object_storage import resolve_public_image_url

GRAPH_BASE_URL = "https://graph.threads.net"
PROFILE_FIELDS = "id,username,name,threads_profile_picture_url,threads_biography,is_verified"
DAILY_ACCOUNT_QUOTA = 50  # Architecture §3.6 internal safety cap (official is 250/24h)
CIRCUIT_BREAKER_HOURS = 2
TOKEN_REFRESH_THRESHOLD_DAYS = 7  # PRD-v5.1 API-3: Auto-refresh within 7 days of expiry

_TOKEN_QUERY_RE = re.compile(r"(access_token|client_secret|code)=[^&\s'\"\\]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)


def sanitize_error_message(message: str) -> str:
    """Strip any access_token / client_secret / code query params or Bearer tokens before logging/returning."""
    cleaned = _TOKEN_QUERY_RE.sub(r"\1=***", str(message))
    cleaned = _BEARER_RE.sub(r"\1***", cleaned)
    return cleaned

def reset_circuit_breakers() -> None:
    coordination.reset_circuit_breakers()


def get_account_circuit_open_until(account_id: str, now: datetime | None = None) -> datetime | None:
    """Return the active circuit-breaker expiry timestamp for an account (Redis-shared when enabled)."""
    return coordination.get_circuit_open_until(account_id, now=now)


def _raise_safe_graph_error(resp: httpx.Response) -> None:
    if resp.is_success:
        return
    if resp.status_code == 429 or resp.status_code >= 500:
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


def exchange_code_for_short_token(
    code: str,
    *,
    app_id: str,
    app_secret: str,
    redirect_uri: str,
    http_client: httpx.Client | None = None,
) -> dict:
    """Meta Threads OAuth Step 2: exchange authorization code for short-lived access token."""

    client = http_client or httpx.Client(timeout=20.0)
    close_after = http_client is None
    try:
        resp = client.post(
            f"{GRAPH_BASE_URL}/oauth/access_token",
            data={
                "client_id": app_id,
                "client_secret": app_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        _raise_safe_graph_error(resp)
        return resp.json()
    finally:
        if close_after:
            client.close()


def exchange_short_for_long_token(
    short_token: str,
    *,
    app_secret: str,
    http_client: httpx.Client | None = None,
) -> tuple[str, int]:
    """Meta Threads OAuth Step 3: exchange short-lived token for 60-day long-lived token."""

    client = http_client or httpx.Client(timeout=20.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/access_token",
            params={
                "grant_type": "th_exchange_token",
                "client_secret": app_secret,
                "access_token": short_token,
            },
        )
        _raise_safe_graph_error(resp)
        data = resp.json()
        long_token = str(data.get("access_token") or "").strip()
        if not long_token:
            raise RuntimeError("Threads OAuth 未返回有效的长效 access_token")
        expires_in = int(data.get("expires_in") or 5184000)  # default 60 days
        return long_token, expires_in
    finally:
        if close_after:
            client.close()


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
    open_until = coordination.get_circuit_open_until(account_id, now=now)
    if open_until is not None and now < open_until:
        raise RuntimeError(f"账号 {account_id} 处于 429 熔断期，暂停发布直至 {open_until.isoformat()}")

    published_last_24h = coordination.get_account_publishes_last_24h(db, account_id, now=now)
    if published_last_24h >= DAILY_ACCOUNT_QUOTA:
        raise RuntimeError(f"账号 {account_id} 已达 24 小时内部发布配额上限 ({published_last_24h}/{DAILY_ACCOUNT_QUOTA})")


def claim_publish_task(
    db: Session,
    task_id: str,
    *,
    worker_id: str,
    now: datetime | None = None,
) -> bool:
    """Atomically transition PublishTask from SCHEDULED/RETRY_WAIT -> CLAIMED (zero duplicate publish across workers)."""
    ref_now = now or datetime.now(timezone.utc)
    claimed_id = db.execute(
        update(PublishTask)
        .where(
            PublishTask.id == task_id,
            PublishTask.status.in_(("SCHEDULED", "RETRY_WAIT")),
            PublishTask.is_deleted.is_(False),
        )
        .values(status="CLAIMED", locked_by=worker_id, locked_at=ref_now)
        .returning(PublishTask.id)
    ).scalar_one_or_none()
    db.commit()
    return claimed_id is not None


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
        _raise_safe_graph_error(resp)
        data = resp.json()
        account.oauth_access_token = data["access_token"]
        expires_in = int(data.get("expires_in", 60 * 86400))
        account.oauth_token_expires_at = now + timedelta(seconds=expires_in)
        db.flush()
        return True
    finally:
        if close_after:
            client.close()


def _record_usage_counts_cl19(
    db: Session,
    candidate: Candidate,
    now: datetime,
    *,
    task: PublishTask | None = None,
) -> None:
    """PRD-v3 CL-19 & CL-20 & P0-3: Increment element/case usage counts on publish,
    set ReferenceCase.last_used_at for skeletons, and idempotently record CaseUsageLog."""

    refs = list(candidate.references_data or [])
    touched_case_ids: set[str] = set()
    skeleton_case_ids: set[str] = set()

    for r in refs:
        eid = r.get("element_id")
        cid = r.get("case_id")
        slot = r.get("slot")
        if eid:
            elem = db.get(CaseElement, eid)
            if elem is not None:
                elem.use_count += 1
                elem.last_used_at = now
                touched_case_ids.add(elem.case_id)
                if slot == "骨架":
                    skeleton_case_ids.add(elem.case_id)
        if cid:
            touched_case_ids.add(cid)
            if slot == "骨架":
                skeleton_case_ids.add(cid)

    task_id = task.id if task is not None else None
    account_id = (task.account_id if (task is not None and task.account_id) else candidate.account_id)
    threads_post_id = task.threads_post_id if task is not None else None
    preview = (candidate.body or "").strip()[:200]

    for cid in touched_case_ids:
        case_obj = db.get(ReferenceCase, cid)
        if case_obj is None:
            continue

        # Idempotent guard: never double-count or double-insert for the same (case_id, publish_task_id)
        if task_id is not None:
            exists = db.scalar(
                select(CaseUsageLog.id).where(
                    CaseUsageLog.case_id == cid,
                    CaseUsageLog.publish_task_id == task_id,
                )
            )
            if exists is not None:
                continue

        case_obj.usage_count += 1
        if cid in skeleton_case_ids:
            case_obj.last_used_at = now

        db.add(
            CaseUsageLog(
                case_id=cid,
                account_id=account_id,
                candidate_id=candidate.id,
                publish_task_id=task_id,
                threads_post_id=threads_post_id,
                post_type=candidate.post_type or "日常贴",
                body_preview=preview,
                used_at=now,
            )
        )


def _find_already_published_post_id(
    account: Account,
    expected_body: str,
    *,
    http_client: httpx.Client | None = None,
) -> str | None:
    """SCHED-5: Before retrying after a timeout/network error, check Threads API to confirm post wasn't already published."""

    if not account.oauth_access_token:
        return None
    norm_expected = " ".join(expected_body.split()).strip()
    if not norm_expected:
        return None
    try:
        recent = fetch_threads_recent_posts(account.oauth_access_token, limit=5, http_client=http_client)
    except Exception:
        return None
    for post in recent:
        post_text = " ".join(str(post.get("text") or "").split()).strip()
        post_id = str(post.get("id") or "").strip()
        if post_id and post_text == norm_expected:
            return post_id
    return None


def execute_publish_task(
    db: Session,
    task_id: str,
    *,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
    now: datetime | None = None,
    retry_backoff_seconds: float | None = None,
    worker_id: str | None = None,
    defer_retries: bool = False,
) -> PublishTask:
    """Execute Threads Official Graph API two-step publish lifecycle with atomic state transitions.

    State machine: SCHEDULED/RETRY_WAIT --claim--> CLAIMED --> CONTAINER_CREATED --> PUBLISHED
    When `defer_retries=True` (async worker mode), transient failures transition to RETRY_WAIT
    and enqueue a delayed retry job in the same DB transaction with ZERO `time.sleep`.
    """

    now = now or datetime.now(timezone.utc)
    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run
    eff_worker = worker_id or f"sync-{uuid.uuid4().hex[:8]}"

    # Platform global publish kill switch (§2.12)
    from app.services.platform_ops import is_global_publish_kill_switch_enabled

    ks_enabled, ks_reason = is_global_publish_kill_switch_enabled(db)
    if ks_enabled:
        raise ValueError(f"平台全局发布急停开关已启用，暂停全部发布任务：{ks_reason or '紧急维护中'}")

    task = db.get(PublishTask, task_id)
    if task is None:
        raise KeyError(f"PublishTask '{task_id}' not found")

    # ENGAGE-5: Deleted posts must never be re-published
    if task.is_deleted or task.status == "DELETED":
        raise ValueError("该帖子已被人工删除（ENGAGE-5），禁止重新发布")

    if task.status == "CANCELED":
        raise ValueError("该发布任务已取消（CANCELED），不可执行")

    # SCHED-5: Idempotency guard — never double-publish an already published task
    if task.status == "PUBLISHED" or task.threads_post_id:
        return task

    # SCHED-6: Expiry guard — do not backfill past latest_publish_at
    if task.latest_publish_at is not None and now > _as_utc(task.latest_publish_at):
        task.status = "EXPIRED"
        task.error_message = f"已超过最晚发布时间 ({_as_utc(task.latest_publish_at).isoformat()})，按 SCHED-6 规则不补发"
        db.add(
            OutboxEvent(
                tenant_id=task.tenant_id,
                workspace_id=task.workspace_id,
                event_type="publish.expired",
                aggregate_type="publish_task",
                aggregate_id=task.id,
                payload={"task_id": task.id, "account_id": task.account_id},
            )
        )
        db.commit()
        db.refresh(task)
        return task

    # Atomic claim guard: if another worker already claimed this task, exit safely without double-publishing
    if task.status == "CLAIMED" and task.locked_by and task.locked_by != eff_worker:
        return task
    if task.status in {"SCHEDULED", "RETRY_WAIT"}:
        if not claim_publish_task(db, task.id, worker_id=eff_worker, now=now):
            db.refresh(task)
            return task
        db.refresh(task)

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

    max_attempts = 1 if defer_retries else max(1, int(task.max_retries or 3))
    backoff_base = (0.0 if (use_dry_run or http_client is not None) else 0.5) if retry_backoff_seconds is None else retry_backoff_seconds
    last_error: str | None = None
    publish_step_attempted = bool(task.threads_container_id)

    for attempt in range(1, max_attempts + 1):
        try:
            # SCHED-5: Before retrying after a publish-step timeout/error, verify on Threads whether the post already landed
            if (attempt > 1 or task.retry_count > 0) and publish_step_attempted and not use_dry_run:
                remote_post_id = _find_already_published_post_id(account, cand.body, http_client=http_client)
                if remote_post_id:
                    task.threads_post_id = remote_post_id
                    task.status = "PUBLISHED"
                    task.published_at = now
                    task.error_message = None
                    coordination.record_account_publish(account.id, now=now)
                    _record_usage_counts_cl19(db, cand, now, task=task)
                    from app.services.memory import record_post_memory
                    from app.services.life_bible_and_facts import extract_and_record_facts_from_post

                    record_post_memory(
                        db,
                        account_id=account.id,
                        persona_id=cand.persona_id,
                        publish_task_id=task.id,
                        threads_post_id=remote_post_id,
                        source_type="PUBLISHED_POST",
                        body=cand.body,
                        commit=False,
                    )
                    if cand.persona_id:
                        from app.models.account import Persona as _Persona

                        _persona = db.get(_Persona, cand.persona_id)
                        if _persona is not None:
                            extract_and_record_facts_from_post(
                                db,
                                persona=_persona,
                                account_id=account.id,
                                body=cand.body,
                                source_type="published_post",
                                source_ref_id=task.id,
                                introduced_facts=list(cand.introduced_facts or []),
                            )
                    db.add(
                        OutboxEvent(
                            tenant_id=task.tenant_id,
                            workspace_id=task.workspace_id,
                            event_type="publish.published",
                            aggregate_type="publish_task",
                            aggregate_id=task.id,
                            payload={
                                "task_id": task.id,
                                "account_id": account.id,
                                "threads_post_id": remote_post_id,
                                "recovered_idempotently": True,
                            },
                        )
                    )
                    db.commit()
                    db.refresh(task)
                    return task

            _check_account_rate_limit(db, account.id, now)
            refresh_token_if_needed(db, account, now=now, dry_run=use_dry_run, http_client=http_client)

            if use_dry_run:
                container_id = f"dry_container_{uuid.uuid4().hex[:10]}"
                task.threads_container_id = container_id
                task.status = "CONTAINER_CREATED"
                db.flush()
                post_id = f"dry_post_{uuid.uuid4().hex[:10]}"
            else:
                def _on_container_created(cid: str) -> None:
                    nonlocal publish_step_attempted
                    task.threads_container_id = cid
                    task.status = "CONTAINER_CREATED"
                    publish_step_attempted = True
                    db.flush()

                container_id, post_id = _publish_via_graph_api(
                    account, cand, http_client=http_client, on_container_created=_on_container_created
                )

            task.threads_container_id = container_id
            task.threads_post_id = post_id
            task.status = "PUBLISHED"
            task.published_at = now
            task.error_message = None
            coordination.record_account_publish(account.id, now=now)

            _record_usage_counts_cl19(db, cand, now, task=task)
            from app.services.memory import record_post_memory
            from app.services.life_bible_and_facts import extract_and_record_facts_from_post

            record_post_memory(
                db,
                account_id=account.id,
                persona_id=cand.persona_id,
                publish_task_id=task.id,
                threads_post_id=post_id,
                source_type="PUBLISHED_POST",
                body=cand.body,
                commit=False,
            )
            if cand.persona_id:
                from app.models.account import Persona as _Persona

                _persona = db.get(_Persona, cand.persona_id)
                if _persona is not None:
                    extract_and_record_facts_from_post(
                        db,
                        persona=_persona,
                        account_id=account.id,
                        body=cand.body,
                        source_type="published_post",
                        source_ref_id=task.id,
                        introduced_facts=list(cand.introduced_facts or []),
                    )
            db.add(
                OutboxEvent(
                    tenant_id=task.tenant_id,
                    workspace_id=task.workspace_id,
                    event_type="publish.published",
                    aggregate_type="publish_task",
                    aggregate_id=task.id,
                    payload={
                        "task_id": task.id,
                        "account_id": account.id,
                        "threads_post_id": post_id,
                    },
                )
            )
            db.commit()
            db.refresh(task)
            return task
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if status_code == 429:
                coordination.open_circuit_breaker(
                    account.id, open_until=now + timedelta(hours=CIRCUIT_BREAKER_HOURS), now=now
                )
                last_error = f"429 Too Many Requests: 账号已触发 {CIRCUIT_BREAKER_HOURS} 小时熔断"
                break
            if status_code >= 500:
                task.retry_count += 1
                last_error = f"Threads API HTTP {status_code} (重试 {task.retry_count}/{int(task.max_retries or 3)})"
                if defer_retries and task.retry_count < int(task.max_retries or 3):
                    delay_sec = 30 * (2 ** (task.retry_count - 1))
                    task.status = "RETRY_WAIT"
                    task.locked_by = None
                    task.locked_at = None
                    task.error_message = sanitize_error_message(last_error)
                    db.add(
                        AsyncJob(
                            tenant_id=task.tenant_id,
                            workspace_id=task.workspace_id,
                            job_type="publish",
                            status="RETRY_WAIT",
                            stage="retry_wait",
                            payload={"publish_task_id": task.id, "dry_run": use_dry_run},
                            run_after=now + timedelta(seconds=delay_sec),
                            attempts=task.retry_count,
                            max_attempts=int(task.max_retries or 3),
                        )
                    )
                    db.commit()
                    db.refresh(task)
                    return task
                if not defer_retries and attempt < max_attempts:
                    db.flush()
                    if backoff_base > 0:
                        time.sleep(backoff_base * attempt)
                    continue
            else:
                last_error = sanitize_error_message(f"Threads API HTTP {status_code}: {exc.response.text[:300]}")
            break
        except httpx.RequestError as exc:
            task.retry_count += 1
            last_error = sanitize_error_message(f"网络临时故障 ({exc}) [第 {task.retry_count} 次]")
            if defer_retries and task.retry_count < int(task.max_retries or 3):
                delay_sec = 30 * (2 ** (task.retry_count - 1))
                task.status = "RETRY_WAIT"
                task.locked_by = None
                task.locked_at = None
                task.error_message = last_error
                db.add(
                    AsyncJob(
                        tenant_id=task.tenant_id,
                        workspace_id=task.workspace_id,
                        job_type="publish",
                        status="RETRY_WAIT",
                        stage="retry_wait",
                        payload={"publish_task_id": task.id, "dry_run": use_dry_run},
                        run_after=now + timedelta(seconds=delay_sec),
                        attempts=task.retry_count,
                        max_attempts=int(task.max_retries or 3),
                    )
                )
                db.commit()
                db.refresh(task)
                return task
            db.flush()
            if not defer_retries and attempt < max_attempts:
                if backoff_base > 0:
                    time.sleep(backoff_base * attempt)
                continue
            break
        except Exception as exc:
            last_error = sanitize_error_message(str(exc))
            break

    task.status = "FAILED"
    task.locked_by = None
    task.locked_at = None
    task.error_message = sanitize_error_message(last_error or "发布失败")
    db.add(
        OutboxEvent(
            tenant_id=task.tenant_id,
            workspace_id=task.workspace_id,
            event_type="publish.failed",
            aggregate_type="publish_task",
            aggregate_id=task.id,
            payload={"task_id": task.id, "account_id": account.id, "error": task.error_message},
        )
    )
    db.commit()
    db.refresh(task)
    return task


def _publish_via_graph_api(
    account: Account,
    cand: Candidate,
    *,
    http_client: httpx.Client | None = None,
    on_container_created=None,
) -> tuple[str, str]:
    client = http_client or httpx.Client(timeout=45.0)
    close_after = http_client is None
    try:
        # Step 2: Create media/text container — resolve signed public HTTPS image URL so chat/profile PNGs publish as IMAGE!
        public_image_url = resolve_public_image_url(cand.rendered_asset_url)
        media_type = "IMAGE" if public_image_url else "TEXT"
        payload: dict[str, str] = {
            "media_type": media_type,
            "text": cand.body,
            "access_token": account.oauth_access_token,
        }
        if media_type == "IMAGE" and public_image_url:
            payload["image_url"] = public_image_url

        create_resp = client.post(f"{GRAPH_BASE_URL}/v1.0/me/threads", data=payload)
        _raise_safe_graph_error(create_resp)
        container_id = str(create_resp.json()["id"])
        if on_container_created is not None:
            on_container_created(container_id)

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
            if http_client is None:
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
