"""One-time full alignment script: align ReferenceCase (106), CaseElement, InsertionLanguageSample (21),
Persona (from PERSONA DATABASE), and case-archetype-calibration.md into local DB."""

from __future__ import annotations

import io
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.models.account import Persona
from app.models.case import CaseElement, InsertionLanguageSample, ReferenceCase

SHEET_XLSX_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk/export?format=xlsx"
)
CALIBRATION_MD_PATH = (
    REPO_ROOT
    / "doc"
    / "Duet-Threads-2026-11-25"
    / "duet-threads-content-system"
    / "skills"
    / "brand-first-content"
    / "references"
    / "case-archetype-calibration.md"
)

NS = {
    "a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
CASE_ID_RE = re.compile(r"^TH-DATING-\d+$")
SAMPLE_ID_RE = re.compile(r"^IL-\d+$")


def _read_xlsx_sheets(content: bytes) -> dict[str, list[list[str]]]:
    zf = zipfile.ZipFile(io.BytesIO(content))
    shared_strings: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in ss_root.findall("a:si", NS):
            shared_strings.append("".join(t.text or "" for t in si.findall(".//a:t", NS)))

    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}

    def col_to_idx(col_ref: str) -> int:
        letters = "".join(ch for ch in col_ref if ch.isalpha())
        idx = 0
        for ch in letters:
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
        return idx - 1

    sheets: dict[str, list[list[str]]] = {}
    for sh in wb_root.findall(".//a:sheets/a:sheet", NS):
        name = sh.attrib["name"]
        rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
        target = rel_map[rid]
        if not target.startswith("xl/"):
            target = "xl/" + target.lstrip("/")
        ws_root = ET.fromstring(zf.read(target))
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


def _parse_excel_date(raw: str) -> date:
    raw = (raw or "").strip()
    if not raw:
        return date(2026, 10, 1)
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
    return date(2026, 10, 1)


def _cell(row: list[str], idx: int) -> str:
    return row[idx].strip() if idx < len(row) else ""


def _parse_archetype_calibration() -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    """Parse Skill's case-archetype-calibration.md into:
    - archetype_by_case: TH-DATING-xxx -> 'A 长故事／多段串文' ... 'F 正向关系／Green Flag／契合故事'
    - mechanisms_by_case: TH-DATING-xxx -> list of cross-type mechanism labels
    - notes_by_case: TH-DATING-xxx -> list of human-calibrated constraints mentioning that Case
    """
    archetype_by_case: dict[str, str] = {}
    mechanisms_by_case: dict[str, list[str]] = {}
    notes_by_case: dict[str, list[str]] = {}

    if not CALIBRATION_MD_PATH.exists():
        return archetype_by_case, mechanisms_by_case, notes_by_case

    text = CALIBRATION_MD_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    # 1. Parse Case Index table at bottom
    in_index = False
    for line in lines:
        if line.startswith("## Case Index"):
            in_index = True
            continue
        if in_index and line.startswith("|") and not line.startswith("| 主分类") and not line.startswith("| ---"):
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) >= 2:
                arch = parts[0]
                for num_str in re.findall(r"\b(\d{3})\b", parts[1]):
                    archetype_by_case[f"TH-DATING-{num_str}"] = arch

    # 2. Parse Cross-type mechanisms
    in_cross = False
    current_mech = ""
    for line in lines:
        if line.startswith("## 跨类型传播机制"):
            in_cross = True
            continue
        if in_cross and line.startswith("## "):
            in_cross = False
            continue
        if in_cross:
            if line.startswith("### "):
                current_mech = line.replace("### ", "").strip()
            elif current_mech and "Cases `" in line:
                for num_str in re.findall(r"\b(\d{3})\b", line):
                    cid = f"TH-DATING-{num_str}"
                    mechanisms_by_case.setdefault(cid, [])
                    if current_mech not in mechanisms_by_case[cid]:
                        mechanisms_by_case[cid].append(current_mech)

    # 3. Extract bullet-point per-case human calibration notes
    for line in lines:
        if line.startswith("- ") and ("Case " in line or "Cases " in line):
            note = line[2:].strip()
            for num_str in re.findall(r"Case[s]?\s+(\d{3})", note):
                cid = f"TH-DATING-{num_str}"
                notes_by_case.setdefault(cid, [])
                if note not in notes_by_case[cid]:
                    notes_by_case[cid].append(note)

    return archetype_by_case, mechanisms_by_case, notes_by_case


def _parse_sheet1_cards(rows: list[list[str]]) -> dict[str, dict]:
    cards: dict[str, dict] = {}
    i = 0
    n = len(rows)
    while i < n:
        row = rows[i]
        cid = _cell(row, 1)
        if CASE_ID_RE.match(cid):
            title = _cell(row, 0)
            url = _cell(row, 2)
            author = _cell(row, 3) or "@unknown"
            post_date = _parse_excel_date(_cell(row, 4))
            content_type = _cell(row, 5)

            ai_initial: dict[str, str] = {}
            ai_explain: dict[str, str] = {}
            human_review: dict[str, str] = {}
            human_label = ""

            for j in range(i + 1, min(i + 9, n)):
                r2 = rows[j]
                if CASE_ID_RE.match(_cell(r2, 1)):
                    break
                tag = _cell(r2, 0)
                if tag == "AI 初评":
                    ai_initial = {
                        "interaction": _cell(r2, 1),
                        "hook_novelty": _cell(r2, 2),
                        "pain_resonance": _cell(r2, 4) or _cell(r2, 3),
                        "series_potential": _cell(r2, 5) or _cell(r2, 4),
                        "template_adaptability": _cell(r2, 6) or _cell(r2, 5),
                    }
                elif tag == "AI 解释":
                    ai_explain = {
                        "interaction": _cell(r2, 1),
                        "hook_novelty": _cell(r2, 2),
                        "pain_resonance": _cell(r2, 4) or _cell(r2, 3),
                        "series_potential": _cell(r2, 5) or _cell(r2, 4),
                        "template_adaptability": _cell(r2, 6) or _cell(r2, 5),
                    }
                elif "人工" in tag:
                    human_label = tag
                    human_review = {
                        "interaction": _cell(r2, 1),
                        "hook_novelty": _cell(r2, 2),
                        "pain_resonance": _cell(r2, 4) or _cell(r2, 3),
                        "series_potential": _cell(r2, 5) or _cell(r2, 4),
                        "template_adaptability": _cell(r2, 6) or _cell(r2, 5),
                    }

            cards[cid] = {
                "case_id": cid,
                "title_zh": title or cid,
                "url": url or f"https://www.threads.com/search?q={cid}",
                "author": author,
                "post_date": post_date,
                "content_type": content_type,
                "ai_initial": ai_initial,
                "ai_explain": ai_explain,
                "human_review": human_review,
                "has_human_review": bool(human_label and any(human_review.values())),
                "human_label": human_label,
            }
        i += 1
    return cards


def _parse_management(rows: list[list[str]]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in rows[1:]:
        cid = _cell(row, 0)
        if not CASE_ID_RE.match(cid):
            continue
        raw_status = _cell(row, 2)
        if "归档" in raw_status:
            status = "ARCHIVED"
        elif "候选" in raw_status:
            status = "CANDIDATE"
        else:
            status = "ADMITTED"
        try:
            use_cnt = int(float(_cell(row, 3) or "0"))
        except ValueError:
            use_cnt = 0
        out[cid] = {
            "case_id": cid,
            "title_zh": _cell(row, 1),
            "status": status,
            "raw_status": raw_status,
            "use_count": use_cnt,
            "last_used": _cell(row, 4),
            "archive_reason": _cell(row, 6),
            "notes": _cell(row, 8),
            "snapshot_link": _cell(row, 9),
        }
    return out


def _parse_archive(rows: list[list[str]]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in rows[1:]:
        cid = _cell(row, 0)
        if not CASE_ID_RE.match(cid):
            continue
        out[cid] = {
            "case_id": cid,
            "title_zh": _cell(row, 1),
            "url": _cell(row, 2),
            "author": _cell(row, 3),
            "archive_type": _cell(row, 4),
            "first_post": _cell(row, 5),
            "author_thread": _cell(row, 6),
            "author_comment_additions": _cell(row, 7),
            "main_visible_comments": _cell(row, 8),
        }
    return out


def _infer_canonical_classification(
    cid: str,
    card: dict,
    archive: dict,
    archetype: str | None,
) -> tuple[str, str, str, str, str]:
    """Return canonical assembly.py-compatible (form, valence, usage_scope, carrier, insertion)."""
    ctype = (card.get("content_type") or "").lower()
    title = (card.get("title_zh") or "").lower()
    text = (archive.get("first_post") or "").lower()
    combined = f"{ctype} {title} {text}"
    arch = archetype or ""

    # 1. Canonical form matching assembly.py GENRE_ALLOWED_FORMS
    if arch.startswith("C ") or any(k in combined for k in ("screenshot", "chat", "texted", "聊天", "截图", "对话")):
        if any(k in combined for k in ("profile", "scorecard", "资料卡", "评分", "kevin")):
            form = "截图（资料卡）"
        else:
            form = "短文 + 聊天截图"
        carrier = "界面"
    elif arch.startswith("E ") or any(k in combined for k in ("question", "ask", "提问")):
        form = "提问"
        carrier = "无"
    else:
        form = "短故事"
        carrier = "文字"

    # 2. Valence
    if cid in {"TH-DATING-004", "TH-DATING-015", "TH-DATING-016", "TH-DATING-019", "TH-DATING-020", "TH-DATING-021", "TH-DATING-022", "TH-DATING-032", "TH-DATING-035", "TH-DATING-037", "TH-DATING-039", "TH-DATING-040", "TH-DATING-043", "TH-DATING-047", "TH-DATING-052", "TH-DATING-076", "TH-DATING-094"} or any(
        k in combined for k in ("red flag", "cheating", "ghost", "喝醉", "拉黑", "没钱", "控诉", "背叛", "越界")
    ):
        valence = "负向"
    elif arch.startswith("F ") or any(
        k in combined for k in ("green flag", "cute", "respectful", "恋爱", "装好了椅子", "立刻见面", "契合", "甜蜜")
    ):
        valence = "正向"
    else:
        valence = "中性"

    num = int(cid.split("-")[-1])
    has_human = bool(card.get("has_human_review"))

    # 3. usage_scope & insertion (enforcing CASE-4 and human calibration rules)
    if cid in {"TH-DATING-004", "TH-DATING-072"}:
        # 004: ad skepticism negative case; 072: public comment matchmaking conflict
        usage_scope = "辅助"
        insertion = "禁止"
        carrier = "无"
    elif valence == "负向":
        usage_scope = "辅助"
        insertion = "禁止"
        carrier = "无"
    elif num >= 101 and not has_human:
        # PRD-v5.1 CASE-4: 101+ AI-only cases cannot be PR skeleton
        usage_scope = "辅助"
        insertion = "有条件"
    elif arch.startswith("D "):
        # Opinion/judgment posts are primarily auxiliary unless strong story
        usage_scope = "辅助"
        insertion = "禁止"
        carrier = "无"
    elif form == "提问":
        usage_scope = "互动"
        insertion = "禁止"
        carrier = "无"
    else:
        usage_scope = "主体"
        insertion = "允许" if valence == "正向" else "有条件"

    # Special human calibration override: Case 097 uses Duet chat UI without text mention
    if cid == "TH-DATING-097":
        form = "短文 + 聊天截图"
        carrier = "界面"
        insertion = "允许"

    return form, valence, usage_scope, carrier, insertion


def _align_insertion_library(db, rows: list[list[str]]) -> int:
    count = 0
    for row in rows[1:]:
        sid = _cell(row, 0)
        if not SAMPLE_ID_RE.match(sid):
            continue
        brand_src = _cell(row, 1) or "Duet"
        src_url = _cell(row, 2) or None
        author = _cell(row, 3) or None
        pub_label = _cell(row, 4) or None
        excerpt = _cell(row, 5)
        if not excerpt:
            continue
        num = int(sid.split("-")[-1])
        is_team = num >= 16 or "团队" in brand_src or "team" in (src_url or "").lower() or brand_src.lower() == "duet"

        existing = db.get(InsertionLanguageSample, sid)
        if existing is None:
            existing = InsertionLanguageSample(sample_id=sid, excerpt=excerpt)
            db.add(existing)
        existing.brand_source = brand_src
        existing.is_team_template = is_team
        existing.source_url = None if is_team else src_url
        existing.author = None if is_team else author
        existing.published_label = pub_label
        existing.excerpt = excerpt
        existing.mention_pattern = _cell(row, 6)
        existing.mention_position = _cell(row, 7)
        existing.tone = _cell(row, 8)
        existing.why_natural = _cell(row, 9)
        existing.reusable_rule = _cell(row, 10)
        existing.avoid = _cell(row, 11)
        count += 1
    return count


def _align_persona_database(db, rows: list[list[str]]) -> int:
    """Import 7 PERSONA DATABASE personas (without touching existing persona-ny-maya-01)."""
    imported = 0
    for idx, row in enumerate(rows[1:], start=1):
        handle_raw = _cell(row, 0)
        short_name = _cell(row, 1)
        status_raw = _cell(row, 2)
        if not short_name:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", handle_raw.lstrip("@").lower()).strip("-") or f"draft-{idx}"
        pkey = f"sheet-{slug}"
        conf_status = "confirmed" if "现用" in status_raw else "draft"
        tone = _cell(row, 4)
        backstory = _cell(row, 3)
        directions = _cell(row, 5)
        continuity = _cell(row, 6)
        hooks = _cell(row, 7)
        insertion_style = _cell(row, 8)
        must_avoid_raw = _cell(row, 9)

        # Respect explicit human-calibrated casing rules!
        if "句首正常大写" in tone or "标准英文大小写" in tone or "不采用全小写" in tone:
            casing = "sentence_case"
        else:
            casing = "mixed_natural"

        must_avoid = [x.strip() for x in re.split(r"[；;。]", must_avoid_raw) if x.strip()]
        tone_instructions = (
            f"语气与性格: {tone} | 内容方向: {directions} | 剧情连续性: {continuity} | "
            f"适合形式: {hooks} | 品牌植入方式: {insertion_style}"
        )

        existing = db.scalar(select(Persona).where(Persona.persona_key == pkey))
        if existing is None:
            p = Persona(
                persona_key=pkey,
                brand_id="duet-us",
                confirmation_status=conf_status,
                name=short_name,
                backstory=backstory,
                personality_traits=[t.strip() for t in re.split(r"[、，,；;]", tone) if t.strip()][:6],
                tone_instructions=tone_instructions,
                writing_style={
                    "casing": casing,
                    "insertion_preference": insertion_style,
                    "storyline_continuity": continuity,
                    "source_handle": handle_raw,
                },
                allowed_genres=["short-story", "chat-log", "ask"],
                allowed_skeletons={"mode": "all_except", "excluded_case_ids": ["TH-DATING-004"]},
                must_avoid_topics=must_avoid,
                pr_ratio_cap=0.35,
                publish_policy={"daily_limit": 2, "weekly_pr_target": 0.35},
            )
            db.add(p)
            imported += 1
        else:
            existing.confirmation_status = conf_status
            existing.name = short_name
            existing.backstory = backstory
            existing.tone_instructions = tone_instructions
            existing.must_avoid_topics = must_avoid
            existing.writing_style = {
                **(existing.writing_style or {}),
                "casing": casing,
                "insertion_preference": insertion_style,
                "storyline_continuity": continuity,
                "source_handle": handle_raw,
            }
    return imported


def align_database() -> None:
    print("Fetching Google Sheet master library...")
    resp = httpx.get(SHEET_XLSX_URL, follow_redirects=True, timeout=60.0)
    resp.raise_for_status()
    sheets = _read_xlsx_sheets(resp.content)

    cards = _parse_sheet1_cards(sheets["Sheet1"])
    mgmt = _parse_management(sheets["CASE MANAGEMENT"])
    arch = _parse_archive(sheets["SOURCE ARCHIVE｜原帖存档"])
    arch_by_case, mech_by_case, notes_by_case = _parse_archetype_calibration()

    all_ids = sorted(set(cards.keys()) | set(mgmt.keys()) | set(arch.keys()))
    print(
        f"Parsed Sheet: Sheet1={len(cards)}, MGMT={len(mgmt)}, ARCHIVE={len(arch)}, "
        f"Calibration archetypes={len(arch_by_case)}, mechanisms={len(mech_by_case)}"
    )

    db = SessionLocal()
    try:
        existing_map = {c.case_id: c for c in db.scalars(select(ReferenceCase)).all()}
        seed_v1_ids = {f"TH-DATING-{i:03d}" for i in range(1, 11)}
        # Actually check which ones had hand-crafted seed-v1 elements (e.g. non -EL-SKEL element_ids)
        updated_cases = 0
        updated_elements = 0

        for cid in all_ids:
            c_info = cards.get(cid, {"case_id": cid})
            m_info = mgmt.get(cid, {})
            a_info = arch.get(cid, {})
            archetype = arch_by_case.get(cid)
            mechanisms = mech_by_case.get(cid, [])
            cal_notes = notes_by_case.get(cid, [])

            title_zh = c_info.get("title_zh") or m_info.get("title_zh") or a_info.get("title_zh") or cid
            url = c_info.get("url") or a_info.get("url") or f"https://www.threads.com/search?q={cid}"
            author = c_info.get("author") or a_info.get("author") or "@unknown"
            post_date = c_info.get("post_date") or date(2026, 10, 1)
            status = m_info.get("status", "ADMITTED")
            has_human = bool(c_info.get("has_human_review"))
            human_conf = "已确认" if has_human else "仅AI初评"

            form, valence, usage_scope, carrier, insertion = _infer_canonical_classification(
                cid, c_info, a_info, archetype
            )

            source_payload = {
                "archive_type": a_info.get("archive_type") or "Unknown",
                "first_post": a_info.get("first_post") or "",
                "author_thread": a_info.get("author_thread") or "",
                "author_comment_additions": a_info.get("author_comment_additions") or "",
                "main_visible_comments": a_info.get("main_visible_comments") or "",
                "snapshot_link": m_info.get("snapshot_link") or "",
            }
            assessment_payload = {
                "content_type": c_info.get("content_type") or "",
                "archetype": archetype or "",
                "cross_mechanisms": mechanisms,
                "ai_initial": c_info.get("ai_initial") or {},
                "ai_explain": c_info.get("ai_explain") or {},
                "human_review": c_info.get("human_review") or {},
                "human_label": c_info.get("human_label") or "",
                "sheet_notes": m_info.get("notes") or "",
                "archive_reason": m_info.get("archive_reason") or "",
            }

            obj = existing_map.get(cid)
            if obj is None:
                obj = ReferenceCase(
                    case_id=cid,
                    title_zh=title_zh,
                    url=url,
                    author=author,
                    post_date=post_date,
                    market="US",
                    language="en",
                    human_confirmation=human_conf,
                    status=status,
                    source=source_payload,
                    assessment=assessment_payload,
                    form=form,
                    valence=valence,
                    legacy_archetype=archetype or c_info.get("content_type") or None,
                    usage_scope=usage_scope,
                    carrier=carrier,
                    insertion=insertion,
                    constraints=[],
                    usage_count=m_info.get("use_count", 0),
                )
                db.add(obj)
                db.flush()
            else:
                obj.title_zh = title_zh
                obj.url = url
                obj.author = author
                obj.post_date = post_date
                obj.status = status
                obj.human_confirmation = human_conf
                if source_payload["first_post"]:
                    obj.source = {**(obj.source or {}), **source_payload}
                obj.assessment = {**(obj.assessment or {}), **assessment_payload}
                obj.legacy_archetype = archetype or obj.legacy_archetype
                # Upgrade non-seed cases to canonical assembly.py forms & classification
                if cid not in seed_v1_ids or obj.form.startswith(("纯文-", "图文-")):
                    obj.form = form
                    obj.valence = valence
                    obj.usage_scope = usage_scope
                    obj.carrier = carrier
                    obj.insertion = insertion

            # Merge human calibration notes + CASE-4 constraints cleanly (deduplicated)
            merged_constraints = list(obj.constraints or [])
            for cn in cal_notes:
                tag = f"[人工校准] {cn}"
                if tag not in merged_constraints:
                    merged_constraints.append(tag)
            if not has_human and int(cid.split("-")[-1]) >= 101:
                c4 = "CASE-4：101号起无人工反馈案例，仅作局部元素，不作 PR 帖骨架"
                if c4 not in merged_constraints:
                    merged_constraints.append(c4)
            obj.constraints = merged_constraints
            updated_cases += 1

            # Ensure canonical element roles matching assembly.py ('故事结构' / '视觉证据' / '语言节奏' / '评论入口')
            existing_elems = list(
                db.scalars(select(CaseElement).where(CaseElement.case_id == cid)).all()
            )
            for el in existing_elems:
                if el.role == "骨架":
                    el.role = "视觉证据" if obj.form in {"短文 + 聊天截图", "截图（资料卡）"} else "故事结构"
                    updated_elements += 1
                elif el.role == "Hook":
                    el.role = "语言节奏"
                    updated_elements += 1

            if not existing_elems:
                ai_exp = c_info.get("ai_explain") or {}
                evidence = (a_info.get("first_post") or title_zh)[:280]
                primary_role = "视觉证据" if obj.form in {"短文 + 聊天截图", "截图（资料卡）"} else "故事结构"
                db.add(
                    CaseElement(
                        element_id=f"{cid}-EL-SKEL",
                        case_id=cid,
                        role=primary_role,
                        mechanism=(ai_exp.get("pain_resonance") or title_zh)[:240],
                        pattern=(ai_exp.get("template_adaptability") or f"围绕「{title_zh}」的结构推进")[:400],
                        evidence=evidence,
                    )
                )
                updated_elements += 1
                if ai_exp.get("hook_novelty"):
                    db.add(
                        CaseElement(
                            element_id=f"{cid}-EL-HOOK",
                            case_id=cid,
                            role="语言节奏",
                            mechanism=ai_exp["hook_novelty"][:240],
                            pattern=ai_exp["hook_novelty"][:400],
                            evidence=evidence,
                        )
                    )
                    updated_elements += 1
                if ai_exp.get("interaction"):
                    db.add(
                        CaseElement(
                            element_id=f"{cid}-EL-CMT",
                            case_id=cid,
                            role="评论入口",
                            mechanism=ai_exp["interaction"][:240],
                            pattern=ai_exp["interaction"][:400],
                            evidence=(a_info.get("main_visible_comments") or evidence)[:280],
                        )
                    )
                    updated_elements += 1

        il_count = _align_insertion_library(db, sheets.get("INSERTION LANGUAGE LIBRARY", []))
        persona_added = _align_persona_database(db, sheets.get("PERSONA DATABASE", []))

        db.commit()
        total_cases = len(db.scalars(select(ReferenceCase)).all())
        total_elems = len(db.scalars(select(CaseElement)).all())
        total_il = len(db.scalars(select(InsertionLanguageSample)).all())
        total_personas = len(db.scalars(select(Persona)).all())
        print(
            f"Full Skill alignment complete: cases={total_cases} (updated={updated_cases}), "
            f"elements={total_elems} (role-aligned={updated_elements}), "
            f"insertion_samples={total_il} (synced={il_count}), personas={total_personas} (new={persona_added})"
        )
    finally:
        db.close()


if __name__ == "__main__":
    align_database()
