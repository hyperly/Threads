from datetime import datetime, timezone

from app.core.config import settings
from app.core.security import create_session_token, hash_password
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.publish import PublishTask
from app.models.user import User


def test_billing_summary_meters_live_usage_and_daily_series(client, db_session):
    acc = Account(handle="bill_acc", display_name="Bill Acc", oauth_access_token="tok_1234567890")
    db_session.add(acc)
    db_session.flush()

    cand = Candidate(
        account_id=acc.id,
        genre="short-story",
        post_type="日常贴",
        body="testing billing metering",
        review_status="APPROVED",
        ai_flavor_score=0.1,
    )
    db_session.add(cand)
    db_session.flush()

    pub = PublishTask(
        candidate_id=cand.id,
        account_id=acc.id,
        scheduled_at=datetime.now(timezone.utc),
        status="PUBLISHED",
        published_at=datetime.now(timezone.utc),
    )
    db_session.add(pub)
    db_session.commit()

    r = client.get("/api/v1/billing/summary")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["subscription"]["plan_key"] == "pro"
    assert len(data["plans"]) == 3
    assert len(data["daily_usage"]) == 14

    meters = {m["key"]: m for m in data["meters"]}
    assert meters["llm_generations"]["used"] >= 1
    assert meters["accounts"]["used"] >= 1
    assert meters["published_posts"]["used"] >= 1
    assert meters["members"]["used"] >= 1


def test_billing_plan_switch_and_hard_quota_enforcement(client, db_session):
    # Switch to starter with hard limits enabled and custom accounts limit = 1
    r_upd = client.put(
        "/api/v1/billing/subscription",
        json={
            "plan_key": "starter",
            "billing_cycle": "yearly",
            "enforce_hard_limits": True,
            "custom_accounts_limit": 1,
            "billing_email": "finance@acme.io",
        },
    )
    assert r_upd.status_code == 200, r_upd.text
    sub = r_upd.json()["subscription"]
    assert sub["plan_key"] == "starter"
    assert sub["billing_cycle"] == "yearly"
    assert sub["enforce_hard_limits"] is True
    assert sub["billing_email"] == "finance@acme.io"

    # Seed 1 account so limit (1/1) is reached
    db_session.add(Account(handle="quota_one", display_name="Quota One", oauth_access_token="tok_1234567890"))
    db_session.commit()

    # Creating a 2nd account should be blocked with HTTP 402 Payment Required
    r_blocked = client.post(
        "/api/v1/accounts",
        json={
            "handle": "quota_two",
            "display_name": "Quota Two",
            "oauth_access_token": "tok_abcdefghij123",
            "verify_before_save": False,
        },
    )
    assert r_blocked.status_code == 402, r_blocked.text
    assert "配额" in r_blocked.json()["detail"] or "上限" in r_blocked.json()["detail"]

    # Upgrading to enterprise + clearing overrides unlocks account creation
    r_ent = client.put(
        "/api/v1/billing/subscription",
        json={"plan_key": "enterprise", "clear_custom_overrides": True},
    )
    assert r_ent.status_code == 200
    assert r_ent.json()["subscription"]["custom_accounts_limit"] is None


def test_billing_subscription_update_requires_admin_rbac(client, db_session, monkeypatch):
    op = User(
        username="op_bill",
        display_name="Op",
        role="operator",
        password_hash=hash_password("OperatorPass123!"),
        is_active=True,
    )
    adm = User(
        username="adm_bill",
        display_name="Adm",
        role="admin",
        password_hash=hash_password("AdminPass123!"),
        is_active=True,
    )
    db_session.add_all([op, adm])
    db_session.commit()

    monkeypatch.setattr(settings, "api_auth_enabled", True)

    op_tok = create_session_token(op.username, user_id=op.id, role=op.role)
    r_403 = client.put(
        "/api/v1/billing/subscription",
        json={"plan_key": "enterprise"},
        cookies={"threads_session": op_tok},
    )
    assert r_403.status_code == 403

    adm_tok = create_session_token(adm.username, user_id=adm.id, role=adm.role)
    r_200 = client.put(
        "/api/v1/billing/subscription",
        json={"plan_key": "enterprise"},
        cookies={"threads_session": adm_tok},
    )
    assert r_200.status_code == 200
