import base64
import json

from app.models.case import ReferenceCase
from app.services.seed_loader import load_seed_cases


def test_case_online_edit_and_batch_import_csv_json(client, db_session):
    load_seed_cases(db_session)

    # Pick an existing seeded case and record a usage_count to verify edits/imports preserve it
    case_obj = db_session.query(ReferenceCase).order_by(ReferenceCase.case_id.asc()).first()
    assert case_obj is not None
    case_obj.usage_count = 3
    db_session.commit()
    cid = case_obj.case_id

    # 1. Online edit via PATCH /api/v1/cases/{case_id}
    first_elem = case_obj.elements[0]
    r_patch = client.patch(
        f"/api/v1/cases/{cid}",
        json={
            "title_zh": "在线编辑后的标题",
            "human_confirmation": "仅AI初评",
            "insertion": "有条件",
            "insertion_note": "仅允许结尾自然提及",
            "constraints": ["新约束A", "新约束B"],
            "first_post": "updated archived first post text for verification.",
            "elements": [
                {
                    "element_id": first_elem.element_id,
                    "role": first_elem.role,
                    "mechanism": "更新后的核心机制",
                    "pattern": "updated pattern {x}",
                    "evidence": "首帖全文",
                }
            ],
        },
    )
    assert r_patch.status_code == 200, r_patch.text
    body = r_patch.json()
    assert body["title_zh"] == "在线编辑后的标题"
    assert body["human_confirmation"] == "仅AI初评"
    assert body["usage_count"] == 3
    assert body["source"]["first_post"] == "updated archived first post text for verification."
    assert body["constraints"] == ["新约束A", "新约束B"]
    assert any(e["mechanism"] == "更新后的核心机制" for e in body["elements"])

    # 2. Batch CSV import (1 update to existing cid + 1 brand new TH-DATING-888)
    csv_text = (
        "case_id,title_zh,form,valence,usage_scope,carrier,insertion,human_confirmation,constraints,first_post,element_role,element_mechanism,element_pattern\n"
        f"{cid},CSV覆盖更新标题,短故事,正向,主体,文字,允许,已确认,约束1;约束2,csv updated post,故事结构,CSV更新机制,csv pattern\n"
        "TH-DATING-888,CSV新增案例,提问,中性,互动,无,禁止,已确认,不拉踩竞品,what small green flag instantly won you over?,评论入口,低门槛提问,what {green_flag} won you over?\n"
    )
    r_csv = client.post(
        "/api/v1/cases/import",
        json={
            "filename": "batch_update.csv",
            "content_base64": base64.b64encode(csv_text.encode("utf-8")).decode("ascii"),
        },
    )
    assert r_csv.status_code == 200, r_csv.text
    csv_res = r_csv.json()
    assert csv_res["created"] == 1
    assert csv_res["updated"] == 1
    assert csv_res["skipped"] == 0

    # Verify usage_count preserved after CSV update and new case created
    r_get_existing = client.get(f"/api/v1/cases/{cid}")
    assert r_get_existing.json()["title_zh"] == "CSV覆盖更新标题"
    assert r_get_existing.json()["usage_count"] == 3

    r_get_new = client.get("/api/v1/cases/TH-DATING-888")
    assert r_get_new.status_code == 200
    assert r_get_new.json()["form"] == "提问"
    assert len(r_get_new.json()["elements"]) == 1

    # 3. Batch JSON import
    json_payload = [
        {
            "case_id": "TH-DATING-889",
            "title_zh": "JSON新增案例",
            "form": "短文 + 聊天截图",
            "valence": "正向",
            "usage_scope": "主体",
            "carrier": "界面",
            "insertion": "允许",
            "source": {"first_post": "he texted me a whole itinerary for our bookstore date."},
        }
    ]
    r_json = client.post(
        "/api/v1/cases/import",
        json={
            "filename": "cases.json",
            "content_base64": base64.b64encode(json.dumps(json_payload).encode("utf-8")).decode("ascii"),
        },
    )
    assert r_json.status_code == 200, r_json.text
    assert r_json.json()["created"] == 1

    # 4. Unsupported extension rejected with 422
    r_bad = client.post(
        "/api/v1/cases/import",
        json={
            "filename": "notes.txt",
            "content_base64": base64.b64encode(b"hello").decode("ascii"),
        },
    )
    assert r_bad.status_code == 422
