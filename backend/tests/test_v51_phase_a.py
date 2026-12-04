from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.quality_gate import detect_ai_flavor_11_items
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_brand_pack_versioning_rollback_and_market_pack(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)

    # 1. Edit brand pack -> version increments & version snapshot recorded
    upd = client.patch(
        "/api/v1/brands/duet-us",
        json={
            "core_message": "Duet 让真正合拍的人轻松见面 v2",
            "banned_phrases": ["马上找到真爱", "完美匹配", "soulmate algorithm"],
            "change_note": "更新核心母句",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 4
    assert upd.json()["core_message"] == "Duet 让真正合拍的人轻松见面 v2"

    versions = client.get("/api/v1/brands/duet-us/versions").json()
    assert len(versions) >= 2

    # 2. Rollback to v3
    rb = client.post("/api/v1/brands/duet-us/rollback/3")
    assert rb.status_code == 200
    assert rb.json()["version"] == 5
    assert rb.json()["core_message"] == "Duet 让契合的人轻松见面"

    # 3. Create a completely new Brand Pack without touching code (PRD-v5.1 §1.4)
    new_brand = client.post(
        "/api/v1/brands",
        json={
            "brand_id": "acme-coffee-us",
            "name": "Acme Coffee",
            "category": "Specialty Coffee",
            "core_message": "Slow roasted for busy mornings",
            "banned_phrases": ["miracle bean"],
            "forbidden_competitors": ["Starbucks"],
        },
    )
    assert new_brand.status_code == 201
    assert new_brand.json()["brand_id"] == "acme-coffee-us"

    # 4. Market Pack seeded & updatable
    markets = client.get("/api/v1/markets").json()
    assert any(m["market_id"] == "US" for m in markets)


def test_test_api_config_and_selftest_logs(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)

    # Configure Meta App (secret masked in response)
    put_cfg = client.put(
        "/api/v1/test-api/config",
        json={
            "app_name": "Threads Dev App",
            "threads_app_id": "990602627938098",
            "threads_app_secret": "super_secret_value_123456",
            "redirect_uri": "https://localhost:8443/callback",
        },
    )
    assert put_cfg.status_code == 200
    assert put_cfg.json()["threads_app_id"] == "990602627938098"
    assert "super_secret_value" not in put_cfg.json()["threads_app_secret_masked"]

    # Run simulate_publish and check_quota self-tests
    sim = client.post(
        "/api/v1/test-api/selftest",
        json={"account_id": "threads_oauth_acc_8821", "test_type": "simulate_publish"},
    )
    assert sim.status_code == 200
    assert sim.json()["passed"] is True

    quota = client.post(
        "/api/v1/test-api/selftest",
        json={"account_id": "threads_oauth_acc_8821", "test_type": "check_quota"},
    )
    assert quota.status_code == 200
    assert quota.json()["passed"] is True

    logs = client.get("/api/v1/test-api/logs").json()
    assert len(logs) >= 2


def test_qc_11_items_variants_and_review_edit_regenerate(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # 1. Verify 11-item 0-100 AI flavor breakdown
    score_100, breakdown, _ = detect_ai_flavor_11_items(
        "Plot twist: in a world where dating is a landscape — it's not just about swiping, it's about connection — at the end of the day remember that."
    )
    assert len(breakdown) == 11
    assert score_100 >= 50

    # 2. Multi-variant generation (GEN-5: 3 variants)
    var_resp = client.post(
        "/api/v1/generations/variants",
        json={
            "brand_id": "duet-us",
            "persona_key": "persona-ny-maya-01",
            "genre": "short-story",
            "topic": "saturday coffee walk",
            "want_pr": True,
            "fit_point": "muay thai",
            "variant_count": 3,
            "render_asset": False,
            "persist": True,
        },
    )
    assert var_resp.status_code == 200, var_resp.text
    variants = var_resp.json()["variants"]
    assert len(variants) == 3

    cand_id = variants[0]["result"]["candidate"]["id"]
    assert variants[0]["result"]["gate_report"]["brand_substitution_check"] is not None

    # 3. Direct edit in review desk (REVIEW-3) -> saves history & re-runs QC
    edit_resp = client.patch(
        f"/api/v1/candidates/{cand_id}/edit",
        json={
            "body": "told him i fly out friday night.\n\nwe matched on duet over muay thai and he booked a gym pass immediately.\n\nwhat's your favorite green flag?",
            "edit_note": "收紧首句节奏",
        },
    )
    assert edit_resp.status_code == 200, edit_resp.text
    deck_after_edit = edit_resp.json()["review_deck"]
    assert len(deck_after_edit["right_column"]["version_history"]) == 1
    assert len(deck_after_edit["right_column"]["ai_flavor_breakdown"]) == 11

    # 4. Partial regenerate (hook) -> increments version_history & re-runs QC
    regen_resp = client.post(
        f"/api/v1/candidates/{cand_id}/regenerate",
        json={"scope": "hook", "instruction": "make opening punchier"},
    )
    assert regen_resp.status_code == 200, regen_resp.text
    deck_after_regen = regen_resp.json()["review_deck"]
    assert len(deck_after_regen["right_column"]["version_history"]) == 2
