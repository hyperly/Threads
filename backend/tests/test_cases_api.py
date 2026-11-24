from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_cases_and_brands_api_endpoints(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # Health
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # Brands & Personas
    brands_resp = client.get("/api/v1/brands")
    assert brands_resp.status_code == 200
    assert len(brands_resp.json()) == 1
    assert brands_resp.json()[0]["brand_id"] == "duet-us"

    personas_resp = client.get("/api/v1/personas")
    assert personas_resp.status_code == 200
    assert personas_resp.json()[0]["persona_key"] == "persona-ny-maya-01"

    # List cases with filters
    all_cases = client.get("/api/v1/cases").json()
    assert len(all_cases) == 10

    main_cases = client.get("/api/v1/cases", params={"usage_scope": "主体", "valence": "正向"}).json()
    assert len(main_cases) == 4

    # Detail & Audits
    detail = client.get("/api/v1/cases/TH-DATING-005")
    assert detail.status_code == 200
    assert len(detail.json()["elements"]) == 3

    audits = client.get("/api/v1/cases/TH-DATING-005/audits")
    assert audits.status_code == 200
    assert audits.json()[0]["action"] == "ADMIT"

    # Duplicate check via /api/v1/cases/check triggers CL1-07
    dup_payload = {
        "case_id": "TH-DATING-005",
        "title_zh": "重复编号测试",
        "url": "https://www.threads.net/@dup/post/5",
        "author": "@dup",
        "post_date": "2026-10-05",
        "market": "US",
        "language": "en",
        "human_confirmation": "已确认",
        "source": {"first_post": "Test post", "author_thread": [], "visible_comments": [], "evidence_level": "仅首帖"},
        "assessment": {
            "interaction": {"human": "好"},
            "resonance": {"human": "好"},
            "hook": {"human": "好"},
            "series": {"human": "好"},
            "adaptation": {"human": "好"},
        },
        "tags": {"form": "短故事", "valence": "正向"},
        "usage_scope": "主体",
        "carrier": "文字",
        "insertion": "允许",
        "elements": [],
    }
    check_resp = client.post("/api/v1/cases/check", json=dup_payload)
    assert check_resp.status_code == 200
    assert check_resp.json()["passed"] is False
    assert "CL1-07" in check_resp.json()["failed_codes"]
