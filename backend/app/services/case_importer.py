"""Batch importer for ReferenceCase & CaseElement from .xlsx, .csv, or .json uploads.

Uses Python standard library only (zipfile, xml.etree.ElementTree, csv, json) — zero extra pip dependencies.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.case import CaseAdmissionAudit, CaseElement, ReferenceCase

NS = {
    "a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}

MAX_IMPORT_RAW_BYTES = 8 * 1024 * 1024  # 8 MB max decoded upload size
MAX_IMPORT_ROWS = 1000
MAX_XLSX_ENTRIES = 100
MAX_XLSX_SINGLE_ENTRY_BYTES = 5 * 1024 * 1024  # 5 MB per XML entry
MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES = 20 * 1024 * 1024  # 20 MB total decompressed (Zip-bomb guard)


def _safe_xml_fromstring(data: bytes) -> ET.Element:
    """Reject DTD / ENTITY declarations before parsing XML."""
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise ValueError("安全策略阻断：不允许包含 DTD/ENTITY 声明的 XML 文件")
    return ET.fromstring(data)


def _validate_zip_member_path(name: str) -> str:
    norm = name.replace("\\", "/").lstrip("/")
    if not norm or ".." in norm.split("/"):
        raise ValueError(f"安全策略阻断：压缩包包含非法路径 '{name}'")
    return norm


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection when exporting CSV cells."""
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value

CANONICAL_FORMS = {
    "短故事": "短故事",
    "short-story": "短故事",
    "对话体短故事": "对话体短故事",
    "短文 + 聊天截图": "短文 + 聊天截图",
    "短文+聊天截图": "短文 + 聊天截图",
    "chat-log": "短文 + 聊天截图",
    "截图（资料卡）": "截图（资料卡）",
    "截图(资料卡)": "截图（资料卡）",
    "profile-card": "截图（资料卡）",
    "提问": "提问",
    "ask": "提问",
}

CANONICAL_ROLES = {
    "故事结构": "故事结构",
    "视觉证据": "视觉证据",
    "语言节奏": "语言节奏",
    "评论入口": "评论入口",
    "具体细节": "具体细节",
}

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "case_id": ("case_id", "案例编号", "编号", "id", "案例id"),
    "title_zh": ("title_zh", "标题", "中文标题", "案例标题", "title"),
    "url": ("url", "原帖链接", "链接", "threads链接", "source_url"),
    "author": ("author", "作者", "账号", "handle"),
    "post_date": ("post_date", "发布日期", "日期", "date"),
    "market": ("market", "市场"),
    "language": ("language", "语言"),
    "first_post": ("first_post", "原帖全文", "首帖", "正文", "原帖内容", "content"),
    "form": ("form", "形式", "题材形式", "体裁"),
    "valence": ("valence", "情绪", "情绪方向", "正负向"),
    "usage_scope": ("usage_scope", "用途范围", "用途", "scope"),
    "carrier": ("carrier", "载体", "植入载体"),
    "insertion": ("insertion", "植入许可", "是否可植入", "植入"),
    "insertion_note": ("insertion_note", "植入说明", "植入备注"),
    "human_confirmation": ("human_confirmation", "人工确认", "校验状态", "人工校验"),
    "constraints": ("constraints", "约束", "注意事项", "限制"),
    "element_role": ("element_role", "元素角色", "role"),
    "element_mechanism": ("element_mechanism", "核心机制", "传播机制", "mechanism"),
    "element_pattern": ("element_pattern", "结构模式", "模板", "pattern"),
    "element_evidence": ("element_evidence", "元素证据", "evidence"),
}


def _parse_date(raw: Any) -> date:
    s = str(raw or "").strip()
    if not s:
        return date.today()
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    try:
        serial = int(float(s))
        if 40000 <= serial <= 65000:
            return date(1899, 12, 30) + timedelta(days=serial)
    except ValueError:
        pass
    return date.today()


def _normalize_form(raw: str) -> str:
    val = (raw or "").strip()
    if val in CANONICAL_FORMS:
        return CANONICAL_FORMS[val]
    low = val.lower()
    if "聊天" in val or "chat" in low:
        return "短文 + 聊天截图"
    if "资料卡" in val or "profile" in low:
        return "截图（资料卡）"
    if "提问" in val or "ask" in low or "question" in low:
        return "提问"
    return "短故事"


def _normalize_valence(raw: str) -> str:
    val = (raw or "").strip().lower()
    if val in {"正向", "positive", "正"}:
        return "正向"
    if val in {"负向", "negative", "负"}:
        return "负向"
    return "中性"


def _normalize_scope(raw: str) -> str:
    val = (raw or "").strip()
    if val in {"主体", "辅助", "结构", "互动"}:
        return val
    return "主体"


def _normalize_insertion(raw: str) -> str:
    val = (raw or "").strip()
    if val in {"允许", "有条件", "禁止"}:
        return val
    if "禁" in val or "no" in val.lower():
        return "禁止"
    if "条件" in val:
        return "有条件"
    return "允许"


def _normalize_carrier(raw: str) -> str:
    val = (raw or "").strip()
    if val in {"文字", "界面", "无"}:
        return val
    if "界面" in val or "ui" in val.lower():
        return "界面"
    if "无" in val or "none" in val.lower():
        return "无"
    return "文字"


def _parse_constraints(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw or "").strip()
    if not s:
        return []
    parts = re.split(r"[;；|\n]+", s)
    return [p.strip() for p in parts if p.strip()]


def _read_xlsx_first_table(content: bytes) -> list[dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_XLSX_ENTRIES:
            raise ValueError(f"安全策略阻断：XLSX 压缩包条目数超出上限 ({MAX_XLSX_ENTRIES})")
        total_uncompressed = 0
        for info in infos:
            _validate_zip_member_path(info.filename)
            if info.file_size > MAX_XLSX_SINGLE_ENTRY_BYTES:
                raise ValueError("安全策略阻断：XLSX 单文件解压体积超出安全上限 (5MB)")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_XLSX_TOTAL_UNCOMPRESSED_BYTES:
                raise ValueError("安全策略阻断：XLSX 总解压体积超出安全上限 (20MB)，疑似压缩炸弹")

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

        best_rows: list[list[str]] = []
        for sh in wb_root.findall(".//a:sheets/a:sheet", NS):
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
            if len(rows_out) > len(best_rows):
                best_rows = rows_out

    if not best_rows:
        return []

    # Find header row (first row containing a recognized case_id/title header)
    header_idx = 0
    for idx, row in enumerate(best_rows[:10]):
        joined = " ".join(c.lower() for c in row)
        if any(k in joined for k in ("case_id", "案例编号", "编号", "title_zh", "标题")):
            header_idx = idx
            break

    headers = [h.strip() for h in best_rows[header_idx]]
    records: list[dict[str, str]] = []
    for row in best_rows[header_idx + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        rec = {headers[i]: (row[i].strip() if i < len(row) else "") for i in range(len(headers)) if headers[i]}
        records.append(rec)
    return records


def _read_csv_records(content: bytes) -> list[dict[str, str]]:
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise ValueError("无法识别 CSV 文件编码，请另存为 UTF-8 格式")
    reader = csv.DictReader(io.StringIO(text))
    records: list[dict[str, str]] = []
    for row in reader:
        cleaned = {str(k or "").strip(): str(v or "").strip() for k, v in row.items() if k}
        if any(cleaned.values()):
            records.append(cleaned)
    return records


def _map_record(raw: dict[str, Any]) -> dict[str, Any]:
    lowered = {str(k).strip().lower(): v for k, v in raw.items()}
    mapped: dict[str, Any] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias.lower() in lowered and lowered[alias.lower()] not in (None, ""):
                mapped[canonical] = lowered[alias.lower()]
                break
    # Also support nested JSON structure (source.first_post, tags.form, elements)
    if isinstance(raw.get("source"), dict):
        mapped.setdefault("first_post", raw["source"].get("first_post", ""))
        mapped["_raw_source"] = raw["source"]
    if isinstance(raw.get("tags"), dict):
        mapped.setdefault("form", raw["tags"].get("form", ""))
        mapped.setdefault("valence", raw["tags"].get("valence", ""))
    if isinstance(raw.get("elements"), list):
        mapped["_raw_elements"] = raw["elements"]
    return mapped


def import_cases_from_file(
    db: Session,
    *,
    filename: str,
    content_base64: str,
    operator: str = "web-console",
) -> dict[str, Any]:
    """Parse uploaded .xlsx / .csv / .json file and upsert ReferenceCase + CaseElement records."""

    raw_bytes = base64.b64decode(content_base64, validate=True)
    if len(raw_bytes) > MAX_IMPORT_RAW_BYTES:
        raise ValueError(f"上传文件体积超出上限（最大允许 {MAX_IMPORT_RAW_BYTES // (1024 * 1024)}MB）")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if ext == "xlsx":
        records: list[dict[str, Any]] = _read_xlsx_first_table(raw_bytes)
    elif ext == "csv":
        records = _read_csv_records(raw_bytes)
    elif ext == "json":
        parsed = json.loads(raw_bytes.decode("utf-8-sig"))
        if isinstance(parsed, dict) and isinstance(parsed.get("cases"), list):
            records = parsed["cases"]
        elif isinstance(parsed, list):
            records = parsed
        else:
            raise ValueError("JSON 文件需为案例数组 `[...]` 或 `{ \"cases\": [...] }`")
    else:
        raise ValueError(f"不支持的文件格式 '.{ext}'，请上传 .xlsx、.csv 或 .json 文件")

    if len(records) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次批量导入行数超出上限（最多允许 {MAX_IMPORT_ROWS} 行，当前 {len(records)} 行）")

    created = 0
    updated = 0
    skipped = 0
    errors: list[str] = []
    touched_ids: list[str] = []

    for row_num, raw_rec in enumerate(records, start=1):
        try:
            m = _map_record(raw_rec)
            case_id = str(m.get("case_id") or "").strip()
            title_zh = str(m.get("title_zh") or "").strip()
            first_post = str(m.get("first_post") or "").strip()

            if not case_id:
                skipped += 1
                errors.append(f"第 {row_num} 行缺少 case_id / 案例编号，已跳过")
                continue
            if not title_zh and not first_post:
                skipped += 1
                errors.append(f"第 {row_num} 行 ({case_id}) 同时缺少标题与原帖全文，已跳过")
                continue

            existing = db.get(ReferenceCase, case_id)
            form = _normalize_form(str(m.get("form") or (existing.form if existing else "短故事")))
            valence = _normalize_valence(str(m.get("valence") or (existing.valence if existing else "正向")))
            usage_scope = _normalize_scope(str(m.get("usage_scope") or (existing.usage_scope if existing else "主体")))
            carrier = _normalize_carrier(str(m.get("carrier") or (existing.carrier if existing else "文字")))
            insertion = _normalize_insertion(str(m.get("insertion") or (existing.insertion if existing else "允许")))
            insertion_note = str(m.get("insertion_note") if m.get("insertion_note") is not None else (existing.insertion_note if existing else "")).strip()
            human_conf = str(m.get("human_confirmation") or (existing.human_confirmation if existing else "已确认")).strip()
            constraints = _parse_constraints(m.get("constraints")) if m.get("constraints") is not None else (list(existing.constraints or []) if existing else [])
            url = str(m.get("url") or (existing.url if existing else f"https://www.threads.net/import/{case_id}")).strip()
            author = str(m.get("author") or (existing.author if existing else "@imported")).strip()
            market = str(m.get("market") or (existing.market if existing else "US")).strip().upper()
            language = str(m.get("language") or (existing.language if existing else "en")).strip()
            post_dt = _parse_date(m.get("post_date")) if m.get("post_date") else (existing.post_date if existing else date.today())

            if isinstance(m.get("_raw_source"), dict):
                source_obj = dict(m["_raw_source"])
            elif existing is not None:
                source_obj = dict(existing.source or {})
                if first_post:
                    source_obj["first_post"] = first_post
            else:
                source_obj = {
                    "first_post": first_post or title_zh,
                    "author_thread": [],
                    "visible_comments": [],
                    "coverage_note": f"批量导入 ({filename})",
                    "evidence_level": "仅首帖",
                }

            if existing is None:
                case_obj = ReferenceCase(
                    case_id=case_id,
                    title_zh=title_zh or case_id,
                    url=url,
                    author=author,
                    post_date=post_dt,
                    market=market,
                    language=language,
                    human_confirmation=human_conf,
                    source=source_obj,
                    assessment={},
                    form=form,
                    valence=valence,
                    usage_scope=usage_scope,
                    carrier=carrier,
                    insertion=insertion,
                    insertion_note=insertion_note,
                    constraints=constraints,
                    has_unresolved_conflict=False,
                    status="ADMITTED",
                )
                db.add(case_obj)
                db.flush()
                created += 1
            else:
                if title_zh:
                    existing.title_zh = title_zh
                existing.url = url
                existing.author = author
                existing.post_date = post_dt
                existing.market = market
                existing.language = language
                existing.human_confirmation = human_conf
                existing.source = source_obj
                existing.form = form
                existing.valence = valence
                existing.usage_scope = usage_scope
                existing.carrier = carrier
                existing.insertion = insertion
                existing.insertion_note = insertion_note
                existing.constraints = constraints
                updated += 1
                case_obj = existing

            # Upsert elements if provided
            raw_elems = m.get("_raw_elements")
            if isinstance(raw_elems, list) and raw_elems:
                for idx, el in enumerate(raw_elems, start=1):
                    eid = str(el.get("element_id") or f"{case_id}-E{idx}").strip()
                    el_obj = db.get(CaseElement, eid)
                    role = CANONICAL_ROLES.get(str(el.get("role") or "").strip(), "故事结构")
                    mech = str(el.get("mechanism") or "").strip() or "核心传播机制"
                    pat = str(el.get("pattern") or "").strip() or mech
                    ev = str(el.get("evidence") or "首帖全文").strip()
                    if el_obj is None:
                        db.add(CaseElement(element_id=eid, case_id=case_id, role=role, mechanism=mech, pattern=pat, evidence=ev))
                    else:
                        el_obj.role = role
                        el_obj.mechanism = mech
                        el_obj.pattern = pat
                        el_obj.evidence = ev
            elif m.get("element_mechanism") or m.get("element_pattern"):
                eid = f"{case_id}-E1"
                el_obj = db.get(CaseElement, eid)
                role = CANONICAL_ROLES.get(str(m.get("element_role") or "").strip(), "故事结构")
                mech = str(m.get("element_mechanism") or "").strip() or str(m.get("element_pattern") or "").strip()
                pat = str(m.get("element_pattern") or "").strip() or mech
                ev = str(m.get("element_evidence") or "首帖全文").strip()
                if el_obj is None:
                    db.add(CaseElement(element_id=eid, case_id=case_id, role=role, mechanism=mech, pattern=pat, evidence=ev))
                else:
                    el_obj.role = role
                    el_obj.mechanism = mech
                    el_obj.pattern = pat
                    el_obj.evidence = ev
            elif existing is None:
                # Guarantee at least 1 canonical element for newly imported rows so assembly can pick it
                default_role = "评论入口" if form == "提问" else ("视觉证据" if "截图" in form else "故事结构")
                db.add(
                    CaseElement(
                        element_id=f"{case_id}-E1",
                        case_id=case_id,
                        role=default_role,
                        mechanism=title_zh or "核心传播结构",
                        pattern=first_post[:180] if first_post else (title_zh or "核心传播结构"),
                        evidence="首帖全文",
                    )
                )

            db.add(
                CaseAdmissionAudit(
                    case_id=case_id,
                    action="BATCH_IMPORT",
                    cl1_passed=True,
                    cl1_results=[],
                    override_reason=f"批量导入更新：{filename}",
                    operator=operator,
                )
            )
            touched_ids.append(case_id)
        except Exception as exc:
            skipped += 1
            errors.append(f"第 {row_num} 行导入异常：{exc}")

    db.commit()
    return {
        "filename": filename,
        "format": ext,
        "total_rows": len(records),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors[:20],
        "sample_case_ids": touched_ids[:10],
    }
