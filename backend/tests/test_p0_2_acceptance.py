from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_p0_2_four_genres_10_each_pass_rate_over_80_percent(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """PRD-v3 §12 P0-2 acceptance: 10 generations per genre, L1+L2 pass rate >= 80%."""

    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # Render into isolated tmp_path and disable chromium launch in unit test for speed
    from app.core.config import settings

    monkeypatch.setattr(settings, "rendered_assets_dir", str(tmp_path))
    monkeypatch.setattr(settings, "enable_playwright_renderer", False)

    genres = ["short-story", "chat-log", "profile-card", "ask"]
    fit_points = ["muay thai", "vinyl collecting", "late-night ramen", "bouldering", "film photography"]

    for genre in genres:
        l1_l2_passed = 0
        for i in range(10):
            want_pr = (i % 3 == 0) and genre != "ask"
            plan_resp = client.post(
                "/api/v1/generations/plan",
                json={
                    "brand_id": "duet-us",
                    "persona_key": "persona-ny-maya-01",
                    "genre": genre,
                    "topic": f"dating moment {i}",
                    "want_pr": want_pr,
                    "fit_point": fit_points[i % len(fit_points)] if want_pr else None,
                    "seed": i + 100,
                },
            )
            assert plan_resp.status_code == 200, plan_resp.text
            plan_data = plan_resp.json()

            exec_resp = client.post(
                "/api/v1/generations/execute",
                json={"plan": plan_data, "render_asset": True, "persist": True},
            )
            assert exec_resp.status_code == 200, exec_resp.text
            res = exec_resp.json()
            gate = res["gate_report"]

            if gate["blocked_layer"] not in {"L1", "L2"}:
                l1_l2_passed += 1

            if genre in {"chat-log", "profile-card"} and gate["passed"]:
                assert res["rendered_asset_url"] is not None
                rendered_name = res["rendered_asset_url"].split("/")[-1]
                assert (tmp_path / rendered_name).exists()

        assert l1_l2_passed >= 8, f"Genre {genre} L1+L2 pass rate {l1_l2_passed}/10 < 80%"

    # Pending candidates API returns generated candidates
    pending_resp = client.get("/api/v1/candidates/pending", params={"limit": 50})
    assert pending_resp.status_code == 200
    assert len(pending_resp.json()) >= 32
