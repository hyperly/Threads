from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.publish import PublishTask


def test_accounts_crud_token_required_and_delete_guard(client: TestClient, db_session: Session, monkeypatch) -> None:
    # 1. Missing or too-short token must be rejected with 422 (Bug fix verification)
    bad1 = client.post(
        "/api/v1/accounts",
        json={"handle": "@no_token", "display_name": "No Token", "verify_before_save": False},
    )
    assert bad1.status_code == 422

    bad2 = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@short_token",
            "display_name": "Short",
            "oauth_access_token": "   123   ",
            "verify_before_save": False,
        },
    )
    assert bad2.status_code == 422

    # 2. Create with verify_before_save=True using mocked verify_threads_profile
    monkeypatch.setattr(
        "app.api.v1.brands.verify_threads_profile",
        lambda token: {
            "id": "999001",
            "username": "mock_threads_user",
            "name": "Mock User",
            "threads_profile_picture_url": "https://example.com/avatar.jpg",
        },
    )
    created = client.post(
        "/api/v1/accounts",
        json={
            "handle": "mock_threads_user",
            "display_name": "Initial Name",
            "oauth_access_token": "THAA_TEST_VALID_TOKEN_1234567890",
            "verify_before_save": True,
        },
    )
    assert created.status_code == 201, created.text
    acc = created.json()
    assert acc["handle"] == "@mock_threads_user"
    assert acc["display_name"] == "Mock User"
    assert acc["token_masked"].startswith("THAA_T...")
    assert "1234567890" not in acc["token_masked"]
    assert "oauth_access_token" not in acc

    acc_id = acc["id"]

    # 3. Update display_name, status, and rotate token
    patched = client.patch(
        f"/api/v1/accounts/{acc_id}",
        json={
            "display_name": "Updated Name",
            "status": "SUSPENDED",
            "oauth_access_token": "THAA_ROTATED_TOKEN_ABCDEFGHIJ",
            "verify_before_save": False,
        },
    )
    assert patched.status_code == 200
    assert patched.json()["display_name"] == "Updated Name"
    assert patched.json()["status"] == "SUSPENDED"
    assert patched.json()["token_masked"].endswith("EFGHIJ")

    # 4. Filter list by status=ACTIVE excludes SUSPENDED account
    active_list = client.get("/api/v1/accounts", params={"status": "ACTIVE"}).json()
    assert all(item["id"] != acc_id for item in active_list)

    # 5. Verify endpoint works
    ver = client.post(f"/api/v1/accounts/{acc_id}/verify")
    assert ver.status_code == 200
    assert ver.json()["profile"]["username"] == "mock_threads_user"

    # 6. Delete guard: if publish task exists, return 409
    db_session.add(
        PublishTask(
            account_id=acc_id,
            scheduled_at=datetime.now(timezone.utc),
            status="PUBLISHED",
        )
    )
    db_session.commit()
    blocked_del = client.delete(f"/api/v1/accounts/{acc_id}")
    assert blocked_del.status_code == 409

    # 7. Create a clean account with no history and delete it cleanly
    clean = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@clean_temp_acc",
            "display_name": "Temp Acc",
            "oauth_access_token": "THAA_TEMP_TOKEN_9876543210",
            "verify_before_save": False,
        },
    ).json()
    ok_del = client.delete(f"/api/v1/accounts/{clean['id']}")
    assert ok_del.status_code == 200
    assert ok_del.json()["deleted"] is True
