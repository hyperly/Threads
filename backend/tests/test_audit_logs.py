from datetime import datetime, timezone

from app.core.config import settings
from app.core.security import create_session_token, hash_password
from app.models.account import Account
from app.models.brand import Brand, BrandVersion
from app.models.case import CaseAdmissionAudit
from app.models.market import ApiSelfTestLog
from app.models.publish import PublishTask
from app.models.user import User


def test_audit_logs_aggregates_cross_module_events_and_filters(client, db_session):
    acc = Account(handle="audit_acc", display_name="Audit Account", oauth_access_token="tok")
    db_session.add(acc)
    db_session.flush()

    brand = Brand(brand_id="audit-brand", name="Audit Brand", market="US")
    db_session.add(brand)
    db_session.flush()

    db_session.add(
        BrandVersion(
            brand_id="audit-brand",
            version=2,
            snapshot={"name": "Audit Brand"},
            change_note="update banned phrases",
            operator="alice",
        )
    )
    db_session.add(
        CaseAdmissionAudit(
            case_id="TH-AUDIT-001",
            action="ADMIT",
            cl1_passed=True,
            cl1_results=[],
            override_reason="admitted cleanly",
            operator="bob",
        )
    )
    db_session.add(
        PublishTask(
            account_id=acc.id,
            scheduled_at=datetime.now(timezone.utc),
            status="PUBLISHED",
            threads_post_id="th_audit_99",
            published_at=datetime.now(timezone.utc),
        )
    )
    db_session.add(
        ApiSelfTestLog(
            account_id=acc.id,
            test_type="verify_token",
            passed=True,
            summary="token ok",
            detail={"ok": True},
        )
    )
    db_session.commit()

    r_all = client.get("/api/v1/audit/logs")
    assert r_all.status_code == 200, r_all.text
    payload = r_all.json()
    assert payload["total"] >= 4
    assert payload["counts_by_category"]["case"] >= 1
    assert payload["counts_by_category"]["brand"] >= 1
    assert payload["counts_by_category"]["publish"] >= 1
    assert payload["counts_by_category"]["selftest"] >= 1

    r_brand = client.get("/api/v1/audit/logs", params={"category": "brand", "q": "banned phrases"})
    assert r_brand.status_code == 200
    assert r_brand.json()["total"] == 1
    assert r_brand.json()["items"][0]["category"] == "brand"


def test_audit_logs_enforces_admin_rbac_when_auth_enabled(client, db_session, monkeypatch):
    op = User(
        username="op_audit",
        display_name="Operator",
        role="operator",
        password_hash=hash_password("OperatorPass123!"),
        is_active=True,
    )
    adm = User(
        username="adm_audit",
        display_name="Admin",
        role="admin",
        password_hash=hash_password("AdminPass123!"),
        is_active=True,
    )
    db_session.add_all([op, adm])
    db_session.commit()

    monkeypatch.setattr(settings, "api_auth_enabled", True)

    op_tok = create_session_token(op.username, user_id=op.id, role=op.role)
    r_forbidden = client.get("/api/v1/audit/logs", cookies={"threads_session": op_tok})
    assert r_forbidden.status_code == 403

    adm_tok = create_session_token(adm.username, user_id=adm.id, role=adm.role)
    r_ok = client.get("/api/v1/audit/logs", cookies={"threads_session": adm_tok})
    assert r_ok.status_code == 200
