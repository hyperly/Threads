from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.case import CaseUsageLog, ReferenceCase
from app.models.publish import PublishTask
from app.services.assembly import compute_weekly_pr_cap, recommend_next_post_type
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import _record_usage_counts_cl19, execute_publish_task


def test_p0_1_pr_ratio_default_20_zero_cap_and_five_post_cycle(client, db_session):
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # 1. Creating a persona without specifying pr_ratio_cap defaults to 0.20
    r_create = client.post(
        "/api/v1/personas",
        json={
            "persona_id": "persona-p0-default-20",
            "brand_id": "duet-us",
            "display_name": "Default 20% Persona",
        },
    )
    assert r_create.status_code == 201, r_create.text
    assert abs(r_create.json()["pr_ratio_cap"] - 0.20) < 1e-6

    p = db_session.query(Persona).filter(Persona.persona_key == "persona-p0-default-20").first()
    assert p is not None

    # 5-post window at 20% -> cap = 1 PR post (4 daily + 1 PR)
    cap_5, _ = compute_weekly_pr_cap(db_session, weekly_total_posts=5, persona=p)
    assert cap_5 == 1

    # 2. Strict 0% boundary: cap must be 0, never forced to 1
    r_zero = client.patch(f"/api/v1/personas/{p.id}", json={"pr_ratio_cap": 0.0})
    assert r_zero.status_code == 200
    assert r_zero.json()["pr_ratio_cap"] == 0.0
    db_session.refresh(p)
    cap_zero, _ = compute_weekly_pr_cap(db_session, weekly_total_posts=10, persona=p)
    assert cap_zero == 0
    assert recommend_next_post_type(db_session, account_id=None, persona=p) == "日常贴"


def test_p0_2_timezone_random_window_scheduling_and_rollover(client, db_session):
    load_brand_from_json(db_session)

    # Reject invalid IANA timezone
    r_bad = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@bad_tz_user",
            "display_name": "Bad TZ",
            "oauth_access_token": "tok_invalid_tz_12345",
            "verify_before_save": False,
            "timezone": "Mars/Olympus",
        },
    )
    assert r_bad.status_code == 422

    # Create NY (19:00-21:00) and LA (18:00-20:00) accounts
    r_ny = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@ny_window_acc",
            "display_name": "NY Acc",
            "oauth_access_token": "tok_ny_window_123456",
            "verify_before_save": False,
            "timezone": "America/New_York",
            "schedule_config": {
                "posts_per_day": 1,
                "window_start": "19:00",
                "window_end": "21:00",
                "randomize_in_window": True,
            },
        },
    )
    assert r_ny.status_code == 201, r_ny.text
    ny_id = r_ny.json()["id"]

    r_la = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@la_window_acc",
            "display_name": "LA Acc",
            "oauth_access_token": "tok_la_window_123456",
            "verify_before_save": False,
            "timezone": "America/Los_Angeles",
            "schedule_config": {
                "posts_per_day": 1,
                "window_start": "18:00",
                "window_end": "20:00",
                "randomize_in_window": True,
            },
        },
    )
    assert r_la.status_code == 201, r_la.text
    la_id = r_la.json()["id"]

    # Pick a future date (3 days from now) so window is guaranteed open
    future_date = (datetime.now(timezone.utc) + timedelta(days=3)).date()

    for acc_id, tz_name, start_h, end_h in [
        (ny_id, "America/New_York", 19, 21),
        (la_id, "America/Los_Angeles", 18, 20),
    ]:
        r_slot = client.get(f"/api/v1/publish/recommend-slot?account_id={acc_id}&target_date={future_date.isoformat()}")
        assert r_slot.status_code == 200, r_slot.text
        data = r_slot.json()
        assert data["timezone"] == tz_name
        local_dt = datetime.fromisoformat(data["recommended_at"]).astimezone(ZoneInfo(tz_name))
        assert local_dt.date() == future_date
        mins = local_dt.hour * 60 + local_dt.minute
        assert start_h * 60 <= mins <= end_h * 60

    # Occupy future_date on NY account -> next recommend must roll over to future_date + 1 day
    ny_tz = ZoneInfo("America/New_York")
    occupied_utc = datetime(future_date.year, future_date.month, future_date.day, 20, 0, tzinfo=ny_tz).astimezone(timezone.utc)
    db_session.add(
        PublishTask(
            account_id=ny_id,
            scheduled_at=occupied_utc,
            status="SCHEDULED",
        )
    )
    db_session.commit()

    r_next = client.get(f"/api/v1/publish/recommend-slot?account_id={ny_id}&target_date={future_date.isoformat()}")
    assert r_next.status_code == 200
    rolled_local = datetime.fromisoformat(r_next.json()["recommended_at"]).astimezone(ny_tz)
    assert rolled_local.date() == future_date + timedelta(days=1)


def test_p0_3_case_usage_logs_idempotent_and_usages_api(client, db_session):
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    acc = db_session.query(Account).first()
    persona = db_session.query(Persona).first()
    ref_case = db_session.query(ReferenceCase).order_by(ReferenceCase.case_id.asc()).first()
    assert acc and persona and ref_case

    before_count = ref_case.usage_count
    cand = Candidate(
        account_id=acc.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="PR贴",
        body="Mentioned a tiny used bookstore once on Tuesday and he remembered it on Saturday.",
        references_data=[
            {
                "case_id": ref_case.case_id,
                "element_id": ref_case.elements[0].element_id,
                "slot": "骨架",
            }
        ],
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()

    task = PublishTask(
        candidate_id=cand.id,
        account_id=acc.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db_session.add(task)
    db_session.commit()

    # Publish in dry-run -> usage_count += 1 and CaseUsageLog recorded
    published = execute_publish_task(db_session, task.id, dry_run=True)
    assert published.status == "PUBLISHED"

    db_session.refresh(ref_case)
    assert ref_case.usage_count == before_count + 1

    # Re-calling _record_usage_counts_cl19 with same task must be strictly idempotent
    _record_usage_counts_cl19(db_session, cand, datetime.now(timezone.utc), task=published)
    db_session.commit()
    db_session.refresh(ref_case)
    assert ref_case.usage_count == before_count + 1
    log_rows = db_session.query(CaseUsageLog).filter(CaseUsageLog.case_id == ref_case.case_id).all()
    assert len(log_rows) == 1

    # Verify GET /api/v1/cases/{case_id}/usages response
    r_usages = client.get(f"/api/v1/cases/{ref_case.case_id}/usages")
    assert r_usages.status_code == 200, r_usages.text
    payload = r_usages.json()
    assert payload["case_id"] == ref_case.case_id
    assert payload["usage_count"] == before_count + 1
    assert len(payload["usages"]) == 1
    u0 = payload["usages"][0]
    assert u0["account_handle"] == acc.handle
    assert u0["post_type"] == "PR贴"
    assert u0["status"] == "PUBLISHED"
    assert "tiny used bookstore" in u0["body_preview"]


def test_u0_runtime_mode_endpoint_exposes_dry_run_without_secrets(client):
    r = client.get("/api/v1/system/runtime-mode")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["publish_dry_run"] is True
    assert "llm_live" in data
    assert "app_version" in data
    # Zero secret keys leaked
    dumped = str(data).lower()
    assert "api_key" not in dumped and "token" not in dumped and "secret" not in dumped


def test_u1_4_overview_health_wall_and_daily_trends(client):
    r7 = client.get("/api/v1/overview?trend_days=7")
    assert r7.status_code == 200, r7.text
    d7 = r7.json()
    assert d7["trend_days"] == 7
    assert len(d7["daily_trends"]) == 7
    assert isinstance(d7["account_health"], list)
    if d7["account_health"]:
        h0 = d7["account_health"][0]
        assert h0["token_health"] in {"healthy", "expiring", "expired", "missing"}
        assert h0["keepalive_status"] in {"fresh", "stale", "never"}
        assert h0["daily_quota_limit"] == 50
        assert h0["published_last_24h"] >= 0
    if d7["account_ratios"]:
        assert 0.0 <= d7["account_ratios"][0]["pr_ratio_cap"] <= 1.0

    r30 = client.get("/api/v1/overview?trend_days=30")
    assert r30.status_code == 200, r30.text
    d30 = r30.json()
    assert d30["trend_days"] == 30
    assert len(d30["daily_trends"]) == 30


def test_u2_inbox_comments_ignore_and_candidates_library(client, db_session):
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.models.account import Account
    from app.models.candidate import Candidate
    from app.models.memory_engage import PostComment
    from app.models.publish import PublishTask

    acc = db_session.scalar(select(Account).limit(1))
    if acc is None:
        acc = Account(handle="u2_tester", display_name="U2 Tester", oauth_access_token="tok_u2")
        db_session.add(acc)
        db_session.flush()

    cand = Candidate(
        account_id=acc.id,
        genre="short-story",
        post_type="日常贴",
        body="late night walk by the river, forgot my umbrella again.",
        review_status="APPROVED",
        ai_flavor_score=0.12,
    )
    db_session.add(cand)
    db_session.flush()

    task = PublishTask(
        candidate_id=cand.id,
        account_id=acc.id,
        scheduled_at=datetime.now(timezone.utc),
        status="PUBLISHED",
        threads_post_id="th_u2_post_1",
        published_at=datetime.now(timezone.utc),
    )
    db_session.add(task)
    db_session.flush()

    comment = PostComment(
        publish_task_id=task.id,
        account_id=acc.id,
        threads_post_id="th_u2_post_1",
        threads_comment_id="th_u2_cmt_1",
        author_username="reader_u2",
        comment_text="is this an ad or real?",
        is_skepticism=True,
        status="PENDING",
    )
    db_session.add(comment)
    db_session.commit()

    # 1. Candidates library endpoint with filters
    r_cands = client.get("/api/v1/candidates", params={"review_status": "APPROVED", "q": "umbrella"})
    assert r_cands.status_code == 200, r_cands.text
    cands_list = r_cands.json()
    assert any(c["id"] == cand.id for c in cands_list)

    # 2. Inbox comments list endpoint
    r_inbox = client.get("/api/v1/engage/comments", params={"only_skepticism": "true"})
    assert r_inbox.status_code == 200, r_inbox.text
    inbox_list = r_inbox.json()
    matched = [c for c in inbox_list if c["id"] == comment.id]
    assert len(matched) == 1
    assert matched[0]["account_handle"] == acc.handle
    assert "umbrella" in matched[0]["post_body_preview"]

    # 3. Ignore comment endpoint
    r_ign = client.post(f"/api/v1/engage/comments/{comment.id}/ignore")
    assert r_ign.status_code == 200, r_ign.text
    assert r_ign.json()["status"] == "IGNORED"


def test_item5_server_side_pagination_and_total_count_headers(client, db_session):
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.models.account import Account
    from app.models.candidate import Candidate
    from app.models.publish import PublishTask

    acc = db_session.scalar(select(Account).limit(1))
    if acc is None:
        acc = Account(handle="pager_tester", display_name="Pager Tester", oauth_access_token="tok_pg")
        db_session.add(acc)
        db_session.flush()

    for idx in range(5):
        cand = Candidate(
            account_id=acc.id,
            genre="short-story",
            post_type="日常贴" if idx % 2 == 0 else "PR贴",
            body=f"pagination test candidate #{idx} keyword_pg",
            review_status="APPROVED",
            ai_flavor_score=0.1,
        )
        db_session.add(cand)
        db_session.flush()
        db_session.add(
            PublishTask(
                candidate_id=cand.id,
                account_id=acc.id,
                scheduled_at=datetime.now(timezone.utc),
                status="PUBLISHED",
                threads_post_id=f"th_pg_{idx}",
                published_at=datetime.now(timezone.utc),
            )
        )
    db_session.commit()

    # 1. /api/v1/candidates pagination + X-Total-Count
    r_c1 = client.get("/api/v1/candidates", params={"q": "keyword_pg", "offset": 0, "limit": 2})
    assert r_c1.status_code == 200, r_c1.text
    assert len(r_c1.json()) == 2
    assert int(r_c1.headers.get("X-Total-Count", "0")) == 5

    r_c2 = client.get("/api/v1/candidates", params={"q": "keyword_pg", "offset": 4, "limit": 2})
    assert r_c2.status_code == 200
    assert len(r_c2.json()) == 1
    assert int(r_c2.headers.get("X-Total-Count", "0")) == 5

    # 2. /api/v1/cases pagination + X-Total-Count
    r_cases = client.get("/api/v1/cases", params={"offset": 0, "limit": 2})
    assert r_cases.status_code == 200, r_cases.text
    assert "X-Total-Count" in r_cases.headers
    assert len(r_cases.json()) <= 2

    # 3. /api/v1/analytics/posts pagination + post_type & q filters
    r_posts = client.get("/api/v1/analytics/posts", params={"q": "keyword_pg", "offset": 0, "limit": 2})
    assert r_posts.status_code == 200, r_posts.text
    p_data = r_posts.json()
    assert p_data["total_posts"] == 5
    assert len(p_data["items"]) == 2

    r_posts_pr = client.get("/api/v1/analytics/posts", params={"q": "keyword_pg", "post_type": "PR贴"})
    assert r_posts_pr.status_code == 200
    assert r_posts_pr.json()["total_posts"] == 2
