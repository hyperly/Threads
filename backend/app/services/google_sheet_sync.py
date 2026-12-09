"""One-way read-only Google Sheets Case Library Sync (CASE-1).

Supports:
1. Standard 5-tab Duet Master Google Sheet (Sheet1 cards + CASE MANAGEMENT + SOURCE ARCHIVE + INSERTION LANGUAGE LIBRARY).
2. Any generic flat-table Google Sheet (delegated to hardened case_importer).

Security:
- Strictly allows only `https://docs.google.com/spreadsheets/d/<id>` URLs (SSRF-safe).
- Reuses ZIP-bomb / XXE-safe XML parsing.
- Strictly one-way read-only (never writes back to Google Sheets), preserving local `usage_count`, `last_used_at`,
  and historical `CaseUsageLog` records on incremental updates.
"""

from __future__ import annotations

import base64
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import logging
import re
import urllib.parse
import zipfile
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.brand import Brand
from app.models.case import CaseAdmissionAudit, CaseElement, InsertionLanguageSample, ReferenceCase
from app.models.platform import PlatformSetting
from app.models.tenancy import Workspace
from app.services.case_importer import (
    MAX_XLSX_ENTRIES,
    MAX_XLSX_SINGLE_ENTRY_BYTES,
    MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES,
    NS,
    _safe_xml_fromstring,
    _validate_zip_member_path,
    import_cases_from_file,
)

logger = logging.getLogger("threads.google_sheet_sync")

MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
SHEET_ID_PATH_RE = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{16,128})")
RAW_SHEET_ID_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
CASE_ID_RE = re.compile(r"^TH-DATING-\d+$", re.IGNORECASE)
SAMPLE_ID_RE = re.compile(r"^IL-\d+$", re.IGNORECASE)


def _sync_setting_key(workspace_id: str | None) -> str:
    ws = (workspace_id or "ws_default").strip() or "ws_default"
    raw = f"case_sheet_sync:{ws}"
    if len(raw) <= 64:
        return raw
    digest = hashlib.sha256(ws.encode("utf-8")).hexdigest()[:24]
    return f"case_sheet_sync:{digest}"


def normalize_google_sheet_url(raw_url: str) -> tuple[str, str]:
    """Validate a Google Sheets URL (or raw spreadsheet ID) and return (canonical_edit_url, export_xlsx_url)."""
    text = (raw_url or "").strip()
    if not text:
        raise ValueError("请先配置 Google Sheet 案例库链接")

    sheet_id = ""
    if RAW_SHEET_ID_RE.match(text):
        sheet_id = text
    else:
        parsed = urllib.parse.urlparse(text)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Google Sheet 链接必须以 https:// 开头")
        host = (parsed.hostname or "").strip().lower()
        if host != "docs.google.com":
            raise ValueError("出于安全限制，仅允许同步 docs.google.com 域名的 Google Sheet")
        m = SHEET_ID_PATH_RE.search(parsed.path or "")
        if not m:
            raise ValueError("未能从链接中解析出 Google Sheet 文档 ID，请检查链接格式")
        sheet_id = m.group(1)

    canonical = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"
    return canonical, export_url


def _resolve_brand_sheet_url(db: Session) -> str:
    brand = db.scalar(select(Brand).order_by(Brand.created_at.asc()))
    if brand and isinstance(brand.case_library_source, dict):
        url = str(brand.case_library_source.get("url") or "").strip()
        if url:
            return url
    return (settings.seed_case_library_sheet_url or "").strip()


def get_case_sheet_sync_config(db: Session, workspace_id: str | None = None) -> dict[str, Any]:
    key = _sync_setting_key(workspace_id)
    row = db.get(PlatformSetting, key)
    stored = dict(row.value or {}) if row else {}
    brand_url = _resolve_brand_sheet_url(db)
    sheet_url = str(stored.get("sheet_url") or brand_url or "").strip()
    return {
        "sheet_url": sheet_url,
        "brand_sheet_url": brand_url,
        "auto_sync_enabled": bool(stored.get("auto_sync_enabled", False)),
        "sync_interval_minutes": int(stored.get("sync_interval_minutes") or 360),
        "last_sync_at": stored.get("last_sync_at"),
        "last_sync_status": str(stored.get("last_sync_status") or "idle"),
        "last_sync_summary": stored.get("last_sync_summary"),
        "last_sync_error": stored.get("last_sync_error"),
        "updated_by": row.updated_by if row else None,
    }


def save_case_sheet_sync_config(
    db: Session,
    *,
    workspace_id: str | None,
    sheet_url: str,
    auto_sync_enabled: bool = False,
    sync_interval_minutes: int = 360,
    updated_by: str = "admin",
) -> dict[str, Any]:
    clean_url = (sheet_url or "").strip()
    if clean_url:
        canonical, _export = normalize_google_sheet_url(clean_url)
        clean_url = canonical
    elif auto_sync_enabled:
        raise ValueError("开启定时自动同步前，请先填写有效的 Google Sheet 链接")

    interval = max(30, min(1440, int(sync_interval_minutes or 360)))
    key = _sync_setting_key(workspace_id)
    row = db.get(PlatformSetting, key)
    prev = dict(row.value or {}) if row else {}
    payload = {
        **prev,
        "workspace_id": workspace_id or "ws_default",
        "sheet_url": clean_url,
        "auto_sync_enabled": bool(auto_sync_enabled),
        "sync_interval_minutes": interval,
    }
    if row is None:
        row = PlatformSetting(key=key, value=payload, updated_by=updated_by)
        db.add(row)
    else:
        row.value = payload
        row.updated_by = updated_by

    # Keep active Brand's case_library_source.url in sync so BrandView and CasesView agree
    brand = db.scalar(select(Brand).order_by(Brand.created_at.asc()))
    if brand is not None and clean_url:
        src = dict(brand.case_library_source or {})
        src["type"] = "google_sheet"
        src["url"] = clean_url
        brand.case_library_source = src

    db.commit()
    return get_case_sheet_sync_config(db, workspace_id)


def _read_all_xlsx_sheets_safe(content: bytes) -> dict[str, list[list[str]]]:
    """Read all sheets from an .xlsx workbook with ZIP-bomb & XXE guards."""
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_ENTRIES:
            raise ValueError(f"安全策略阻断：工作簿条目数超出上限 ({MAX_XLSX_ENTRIES})")
        total_uncompressed = 0
        for info in infos:
            _validate_zip_member_path(info.filename)
            if info.file_size > MAX_XLSX_SINGLE_ENTRY_BYTES:
                raise ValueError("安全策略阻断：单工作表解压体积超出 5MB 上限")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES:
                raise ValueError("安全策略阻断：工作簿总解压体积超出 20MB 上限")

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = _safe_xml_fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("a:si", NS):
                shared_strings.append("".join(t.text or "" for t in si.findall(".//a:t", NS)))

        wb_root = _safe_xml_fromstring(zf.read("xl/workbook.xml"))
        rels_root = _safe_xml_fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}

        def col_to_idx(col_ref: str) -> int:
            letters = "".join(ch for ch in col_ref if ch.isalpha())
            idx = 0
            for ch in letters:
                idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
            return idx - 1

        sheets: dict[str, list[list[str]]] = {}
        for sh in wb_root.findall(".//a:sheets/a:sheet", NS):
            name = sh.attrib.get("name", "Sheet")
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = _validate_zip_member_path(rel_map[rid])
            if not target.startswith("xl/"):
                target = _validate_zip_member_path("xl/" + target.lstrip("/"))
            ws_root = _safe_xml_fromstring(zf.read(target))
            rows_out: list[list[str]] = []
            for row_el in ws_root.findall(".//a:sheetData/a:row", NS):
                row_dict: dict[int, str] = {}
                max_c = 0
                for c in row_el.findall("a:c", NS):
                    ci = col_to_idx(c.attrib.get("r", "A1"))
                    max_c = max(max_c, ci)
                    t = c.attrib.get("t", "")
                    val = ""
                    if t == "s":
                        v = c.find("a:v", NS)
                        if v is not None and v.text is not None:
                            val = shared_strings[int(v.text)]
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.findall(".//a:t", NS))
                    else:
                        v = c.find("a:v", NS)
                        if v is not None and v.text is not None:
                            val = v.text
                    row_dict[ci] = val.strip()
                rows_out.append([row_dict.get(i, "") for i in range(max_c + 1)])
            sheets[name] = rows_out
    return sheets


def _cell(row: list[str], idx: int) -> str:
    return row[idx].strip() if idx < len(row) else ""


def _parse_excel_date(raw: str) -> date:
    raw = (raw or "").strip()
    if not raw:
        return date.today()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    try:
        serial = int(float(raw))
        if 40000 <= serial <= 60000:
            return date(1899, 12, 30) + timedelta(days=serial)
    except ValueError:
        pass
    return date.today()


def _sync_duet_five_tab_workbook(
    db: Session,
    sheets: dict[str, list[list[str]]],
    *,
    operator: str,
) -> dict[str, Any]:
    """Incremental one-way sync for the standard 5-tab Duet Google Sheet workbook."""
    sheet1_rows = sheets.get("Sheet1") or []
    mgmt_rows = sheets.get("CASE MANAGEMENT") or []
    archive_rows = next(
        (v for k, v in sheets.items() if "SOURCE ARCHIVE" in k.upper() or "原帖存档" in k),
        [],
    )
    insertion_rows = next(
        (v for k, v in sheets.items() if "INSERTION LANGUAGE" in k.upper()),
        [],
    )

    # 1. Parse Sheet1 multi-row cards
    cards: dict[str, dict[str, Any]] = {}
    i = 0
    n = len(sheet1_rows)
    while i < n:
        row = sheet1_rows[i]
        cid = _cell(row, 1).upper()
        if CASE_ID_RE.match(cid):
            ai_initial: dict[str, str] = {}
            human_review: dict[str, str] = {}
            human_label = ""
            for j in range(i + 1, min(i + 9, n)):
                r2 = sheet1_rows[j]
                if CASE_ID_RE.match(_cell(r2, 1)):
                    break
                tag = _cell(r2, 0)
                if tag == "AI 初评":
                    ai_initial = {"interaction": _cell(r2, 1), "hook": _cell(r2, 2)}
                elif "人工" in tag:
                    human_label = tag
                    human_review = {"interaction": _cell(r2, 1), "hook": _cell(r2, 2)}
            cards[cid] = {
                "case_id": cid,
                "title_zh": _cell(row, 0) or cid,
                "url": _cell(row, 2) or f"https://www.threads.com/search?q={cid}",
                "author": _cell(row, 3) or "@unknown",
                "post_date": _parse_excel_date(_cell(row, 4)),
                "content_type": _cell(row, 5),
                "has_human_review": bool(human_label and any(human_review.values())),
                "ai_initial": ai_initial,
                "human_review": human_review,
            }
        i += 1

    # 2. Parse CASE MANAGEMENT
    mgmt: dict[str, dict[str, Any]] = {}
    for row in mgmt_rows[1:]:
        cid = _cell(row, 0).upper()
        if not CASE_ID_RE.match(cid):
            continue
        raw_status = _cell(row, 2)
        if "归档" in raw_status:
            st = "ARCHIVED"
        elif "候选" in raw_status:
            st = "CANDIDATE"
        else:
            st = "ADMITTED"
        mgmt[cid] = {
            "title_zh": _cell(row, 1),
            "status": st,
            "notes": _cell(row, 8),
        }

    # 3. Parse SOURCE ARCHIVE
    archive: dict[str, dict[str, Any]] = {}
    for row in archive_rows[1:]:
        cid = _cell(row, 0).upper()
        if not CASE_ID_RE.match(cid):
            continue
        archive[cid] = {
            "url": _cell(row, 2),
            "author": _cell(row, 3),
            "first_post": _cell(row, 5),
            "author_thread": [p.strip() for p in _cell(row, 6).split("\n") if p.strip()],
            "visible_comments": [p.strip() for p in _cell(row, 8).split("\n") if p.strip()],
        }

    created = 0
    updated = 0
    skipped = 0
    touched_ids: list[str] = []
    errors: list[str] = []

    all_cids = list(dict.fromkeys([*cards.keys(), *mgmt.keys()]))
    for cid in all_cids:
        try:
            card = cards.get(cid, {})
            m_row = mgmt.get(cid, {})
            a_row = archive.get(cid, {})

            title_zh = (card.get("title_zh") or m_row.get("title_zh") or cid).strip()
            url = (card.get("url") or a_row.get("url") or f"https://www.threads.com/search?q={cid}").strip()
            author = (card.get("author") or a_row.get("author") or "@unknown").strip()
            if not author.startswith("@"):
                author = f"@{author}"
            post_date = card.get("post_date") or date.today()
            first_post = a_row.get("first_post") or ""
            status_val = m_row.get("status") or "ADMITTED"

            combined = f"{card.get('content_type', '')} {title_zh} {first_post}".lower()
            if any(k in combined for k in ("screenshot", "chat", "texted", "聊天", "截图", "对话")):
                form = "截图（资料卡）" if any(k in combined for k in ("profile", "资料卡", "评分")) else "短文 + 聊天截图"
                carrier = "界面"
            elif any(k in combined for k in ("question", "ask", "提问")):
                form = "提问"
                carrier = "无"
            else:
                form = "短故事"
                carrier = "文字"

            existing = db.get(ReferenceCase, cid)
            if existing is None:
                source_obj = {
                    "first_post": first_post,
                    "author_thread": a_row.get("author_thread") or [],
                    "visible_comments": a_row.get("visible_comments") or [],
                    "coverage_note": "Google Sheet 主库同步",
                    "evidence_level": "完整存档" if first_post else "仅元数据",
                }
                db.add(
                    ReferenceCase(
                        case_id=cid,
                        title_zh=title_zh,
                        url=url,
                        author=author,
                        post_date=post_date,
                        market="US",
                        language="en",
                        human_confirmation="已确认" if card.get("has_human_review") else "未确认",
                        source=source_obj,
                        assessment={},
                        form=form,
                        valence="中性",
                        usage_scope="主体",
                        carrier=carrier,
                        insertion="允许",
                        insertion_note=m_row.get("notes") or "",
                        constraints=[],
                        status=status_val,
                    )
                )
                default_role = "评论入口" if form == "提问" else ("视觉证据" if "截图" in form else "故事结构")
                db.add(
                    CaseElement(
                        element_id=f"{cid}-E1",
                        case_id=cid,
                        role=default_role,
                        mechanism=title_zh,
                        pattern=(first_post[:180] if first_post else title_zh),
                        evidence="Google Sheet 原帖存档",
                    )
                )
                created += 1
            else:
                # Incremental update: preserve usage_count, last_used_at, and existing elements
                existing.title_zh = title_zh
                existing.url = url
                existing.author = author
                existing.status = status_val
                if first_post:
                    src = dict(existing.source or {})
                    src["first_post"] = first_post
                    if a_row.get("author_thread"):
                        src["author_thread"] = a_row["author_thread"]
                    if a_row.get("visible_comments"):
                        src["visible_comments"] = a_row["visible_comments"]
                    existing.source = src
                if m_row.get("notes"):
                    existing.insertion_note = m_row["notes"]
                updated += 1

            db.add(
                CaseAdmissionAudit(
                    case_id=cid,
                    action="GOOGLE_SHEET_SYNC",
                    cl1_passed=True,
                    cl1_results=[],
                    override_reason="从 Google Sheet 主库只读增量同步",
                    operator=operator,
                )
            )
            touched_ids.append(cid)
        except Exception as exc:
            skipped += 1
            errors.append(f"{cid}: {exc}")

    # 4. Sync INSERTION LANGUAGE LIBRARY if present
    samples_synced = 0
    for row in insertion_rows[1:]:
        sid = _cell(row, 0).upper()
        if not SAMPLE_ID_RE.match(sid):
            continue
        brand_source = _cell(row, 1) or "竞品参考"
        mode = _cell(row, 2) or "自然隐晦称呼"
        en_sample = _cell(row, 3)
        zh_note = _cell(row, 4)
        if not en_sample:
            continue
        existing_s = db.get(InsertionLanguageSample, sid)
        if existing_s is None:
            db.add(
                InsertionLanguageSample(
                    sample_id=sid,
                    brand_source=brand_source[:64],
                    mention_pattern=mode[:128],
                    excerpt=en_sample,
                    why_natural=zh_note,
                    is_team_template="团队" in brand_source,
                )
            )
        else:
            existing_s.brand_source = brand_source[:64]
            existing_s.mention_pattern = mode[:128]
            existing_s.excerpt = en_sample
            existing_s.why_natural = zh_note
        samples_synced += 1

    db.commit()
    return {
        "format_detected": "duet_5tab_master",
        "sheet_tabs": list(sheets.keys()),
        "total_rows": len(all_cids),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "insertion_samples_synced": samples_synced,
        "errors": errors[:20],
        "sample_case_ids": touched_ids[:10],
    }


def sync_cases_from_google_sheet(
    db: Session,
    *,
    workspace_id: str | None = None,
    sheet_url: str | None = None,
    operator: str = "web-console",
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Download a Google Sheet workbook (read-only) and incrementally upsert cases into the local DB."""
    cfg = get_case_sheet_sync_config(db, workspace_id)
    effective_url = (sheet_url or cfg.get("sheet_url") or "").strip()
    canonical_url, export_url = normalize_google_sheet_url(effective_url)
    now_iso = datetime.now(timezone.utc).isoformat()

    def _record_status(status_str: str, summary: dict[str, Any] | None = None, err: str | None = None) -> None:
        key = _sync_setting_key(workspace_id)
        row = db.get(PlatformSetting, key)
        prev = dict(row.value or {}) if row else {}
        val = {
            **prev,
            "workspace_id": workspace_id or "ws_default",
            "sheet_url": canonical_url,
            "last_sync_at": now_iso,
            "last_sync_status": status_str,
            "last_sync_summary": summary,
            "last_sync_error": err,
        }
        if row is None:
            db.add(PlatformSetting(key=key, value=val, updated_by=operator))
        else:
            row.value = val
            row.updated_by = operator
        db.commit()

    try:
        if http_client is not None:
            resp = http_client.get(export_url, follow_redirects=True)
        else:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                resp = client.get(export_url, headers={"User-Agent": "ThreadsContentCore/0.4 (CaseSheetSync)"})

        if resp.status_code in {401, 403}:
            raise RuntimeError("Google Sheet 无公开只读权限（403），请在表格右上角「共享」中设为「知道链接的任何人可查看」")
        if resp.status_code == 404:
            raise RuntimeError("未找到该 Google Sheet（404），请检查链接或文档 ID 是否正确")
        if resp.status_code >= 400:
            raise RuntimeError(f"拉取 Google Sheet 失败（HTTP {resp.status_code}）")

        content = resp.content
        if len(content) > MAX_DOWNLOAD_BYTES:
            raise ValueError("Google Sheet 导出文件超过 10MB 上限")
        if not content.startswith(b"PK"):
            raise RuntimeError(
                "Google Sheet 返回了非 Excel 内容（通常是因为表格未开启「知道链接的任何人可查看」或需要 Google 登录）"
            )

        sheets = _read_all_xlsx_sheets_safe(content)
        is_duet_master = "Sheet1" in sheets and "CASE MANAGEMENT" in sheets

        if is_duet_master:
            report = _sync_duet_five_tab_workbook(db, sheets, operator=operator)
        else:
            b64 = base64.b64encode(content).decode("ascii")
            flat_res = import_cases_from_file(
                db,
                filename="google_sheet.xlsx",
                content_base64=b64,
                operator=operator,
            )
            report = {
                "format_detected": "flat_table",
                "sheet_tabs": list(sheets.keys()),
                "total_rows": flat_res["total_rows"],
                "created": flat_res["created"],
                "updated": flat_res["updated"],
                "skipped": flat_res["skipped"],
                "insertion_samples_synced": 0,
                "errors": flat_res["errors"],
                "sample_case_ids": flat_res["sample_case_ids"],
            }

        report["sheet_url"] = canonical_url
        report["synced_at"] = now_iso
        _record_status("success", summary=report, err=None)
        return report
    except (ValueError, RuntimeError) as exc:
        _record_status("error", summary=None, err=str(exc))
        raise
    except Exception as exc:
        msg = f"连接 Google Sheet 失败：{exc}"
        _record_status("error", summary=None, err=msg)
        raise RuntimeError(msg) from exc


def run_due_case_sheet_sync(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Periodic scheduler job: sync workspaces that enabled automatic Google Sheet case sync."""
    from app.core.tenancy import tenant_context

    now = now or datetime.now(timezone.utc)
    rows = list(
        db.scalars(select(PlatformSetting).where(PlatformSetting.key.like("case_sheet_sync:%"))).all()
    )
    checked = 0
    synced = 0
    failed = 0

    for row in rows:
        cfg = dict(row.value or {})
        if not cfg.get("auto_sync_enabled") or not cfg.get("sheet_url"):
            continue
        checked += 1
        interval = max(30, int(cfg.get("sync_interval_minutes") or 360))
        last_str = cfg.get("last_sync_at")
        if last_str:
            try:
                last_dt = datetime.fromisoformat(str(last_str))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                if now - last_dt < timedelta(minutes=interval):
                    continue
            except ValueError:
                pass

        ws_id = str(cfg.get("workspace_id") or row.key.split(":", 1)[-1])
        ws = db.get(Workspace, ws_id)
        t_id = ws.tenant_id if ws else "org_default"
        try:
            with tenant_context(db, tenant_id=t_id, workspace_id=ws_id):
                sync_cases_from_google_sheet(
                    db,
                    workspace_id=ws_id,
                    sheet_url=str(cfg.get("sheet_url")),
                    operator="scheduler:google_sheet_sync",
                )
            synced += 1
        except Exception as exc:
            failed += 1
            logger.warning("Scheduled Google Sheet sync failed for workspace %s: %s", ws_id, exc)

    return {"checked": checked, "synced": synced, "failed": failed}
