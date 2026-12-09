"""Tests for one-way read-only Google Sheet Case Library Sync (5-tab & flat-table formats, SSRF guard, usage preservation)."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.case import InsertionLanguageSample, ReferenceCase
from app.services.google_sheet_sync import normalize_google_sheet_url, sync_cases_from_google_sheet


def _build_minimal_xlsx(sheets: dict[str, list[list[str]]]) -> bytes:
    """Create a valid minimal .xlsx workbook in memory (no external deps)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        sheet_xml_entries = []
        rel_entries = []
        for idx, (name, rows) in enumerate(sheets.items(), start=1):
            sheet_xml_entries.append(
                f'<sheet name="{escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>'
            )
            rel_entries.append(
                f'<Relationship Id="rId{idx}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )
            row_xml = []
            for r_idx, row in enumerate(rows, start=1):
                cells = []
                for c_idx, val in enumerate(row):
                    col_letter = chr(ord("A") + c_idx)
                    cells.append(
                        f'<c r="{col_letter}{r_idx}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>'
                    )
                row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
            ws_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
            )
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", ws_xml)

        wb_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(sheet_xml_entries)}</sheets></workbook>'
        )
        rels_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(rel_entries)}</Relationships>'
        )
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
    return buf.getvalue()


def test_normalize_google_sheet_url_validates_host_and_extracts_id() -> None:
    canon, exp = normalize_google_sheet_url(
        "https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit?gid=283467959#gid=283467959"
    )
    assert canon == "https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit"
    assert exp == "https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/export?format=xlsx"

    # SSRF non-Google hosts rejected
    for bad in ("http://127.0.0.1:8001/spreadsheets/d/abcdef1234567890", "https://evil.example.com/sheet"):
        try:
            normalize_google_sheet_url(bad)
            raise AssertionError("Should reject non-Google host")
        except ValueError:
            pass


def test_google_sheet_config_api_and_ssrf_guard(client: TestClient) -> None:
    r_get = client.get("/api/v1/cases/google-sheet/config")
    assert r_get.status_code == 200
    assert r_get.json()["auto_sync_enabled"] is False

    r_bad = client.put(
        "/api/v1/cases/google-sheet/config",
        json={"sheet_url": "http://localhost:8001/fake", "auto_sync_enabled": True, "sync_interval_minutes": 60},
    )
    assert r_bad.status_code == 422

    r_ok = client.put(
        "/api/v1/cases/google-sheet/config",
        json={
            "sheet_url": "https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit",
            "auto_sync_enabled": True,
            "sync_interval_minutes": 120,
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["auto_sync_enabled"] is True
    assert r_ok.json()["sync_interval_minutes"] == 120


def test_google_sheet_sync_duet_five_tab_and_preserves_usage_count(db_session: Session) -> None:
    xlsx_bytes = _build_minimal_xlsx(
        {
            "Sheet1": [
                ["标题", "编号", "链接", "作者", "日期", "类型"],
                ["书店偶遇绿旗故事", "TH-DATING-201", "https://threads.net/@demo/201", "@demo", "2026-11-10", "短故事"],
                ["AI 初评", "好", "好"],
                ["人工校验", "好", "好"],
            ],
            "CASE MANAGEMENT": [
                ["Case ID", "Title", "Status", "UseCount", "LastUsed", "LastCheck", "ArchiveReason", "Replacement", "Notes"],
                ["TH-DATING-201", "书店偶遇绿旗故事", "活跃可用", "0", "", "", "", "", "可自然文字植入"],
            ],
            "SOURCE ARCHIVE｜原帖存档": [
                ["Case ID", "Title", "URL", "Author", "ArchiveType", "FirstPost", "AuthorThread", "Additions", "Comments"],
                ["TH-DATING-201", "书店偶遇绿旗故事", "https://threads.net/@demo/201", "@demo", "完整", "He remembered my favorite bookstore.", "", "", ""],
            ],
            "INSERTION LANGUAGE LIBRARY": [
                ["Sample ID", "Brand", "Mode", "English", "Note"],
                ["IL-201", "竞品参考", "自然隐晦称呼", "met him on that purple smiley app", "自然不生硬"],
            ],
        }
    )

    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=xlsx_bytes))
    with httpx.Client(transport=transport) as mock_client:
        rep1 = sync_cases_from_google_sheet(
            db_session,
            workspace_id="ws_default",
            sheet_url="https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit",
            operator="test-admin",
            http_client=mock_client,
        )
        assert rep1["format_detected"] == "duet_5tab_master"
        assert rep1["created"] == 1
        assert rep1["insertion_samples_synced"] == 1

        # Simulate local usage_count = 3 and re-sync -> MUST preserve usage_count=3
        case_row = db_session.get(ReferenceCase, "TH-DATING-201")
        assert case_row is not None
        case_row.usage_count = 3
        db_session.commit()

        rep2 = sync_cases_from_google_sheet(
            db_session,
            workspace_id="ws_default",
            sheet_url="https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit",
            operator="test-admin",
            http_client=mock_client,
        )
        assert rep2["updated"] == 1
        db_session.expire_all()
        assert db_session.get(ReferenceCase, "TH-DATING-201").usage_count == 3
        assert db_session.get(InsertionLanguageSample, "IL-201") is not None


def test_google_sheet_sync_flat_table_fallback(db_session: Session) -> None:
    xlsx_bytes = _build_minimal_xlsx(
        {
            "Cases": [
                ["case_id", "title_zh", "url", "author", "post_date", "form", "valence", "usage_scope", "carrier", "insertion", "first_post"],
                ["TH-DATING-301", "平面表导入案例", "https://threads.net/@flat/301", "@flat", "2026-11-15", "短故事", "正向", "主体", "文字", "允许", "First date felt like old friends."],
            ]
        }
    )
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=xlsx_bytes))
    with httpx.Client(transport=transport) as mock_client:
        rep = sync_cases_from_google_sheet(
            db_session,
            workspace_id="ws_default",
            sheet_url="https://docs.google.com/spreadsheets/d/19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/edit",
            operator="test-admin",
            http_client=mock_client,
        )
        assert rep["format_detected"] == "flat_table"
        assert rep["created"] == 1
        assert db_session.get(ReferenceCase, "TH-DATING-301") is not None
