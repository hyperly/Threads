from __future__ import annotations

import json
import os
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Literal

from app.core.config import settings
from app.core.tenancy import DEFAULT_TENANT_ID
from app.services.object_storage import AssetStorage

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

# Neutral default visual tokens (tenants override via brand.visual_assets / payload.theme)
CHAT_SCALE = 4
CHAT_BASE_W, CHAT_BASE_H = 1080, 1350
CHAT_BG = (255, 255, 255)
CHAT_DEFAULT_PRIMARY = (79, 70, 229)  # Neutral Indigo-600; brand themes inject their own hex
CHAT_INCOMING = (242, 241, 247)  # #F2F1F7
CHAT_TEXT_DARK = (25, 25, 29)  # #19191D
CHAT_TEXT_LIGHT = (255, 255, 255)
CHAT_FONT_SIZE = 43
CHAT_LEFT_MARGIN = 52
CHAT_RIGHT_MARGIN = 52
CHAT_MAX_BUBBLE_WIDTH = 790
CHAT_MIN_BUBBLE_WIDTH = 154
CHAT_PADDING_X = 36
CHAT_PADDING_Y = 24
CHAT_LINE_HEIGHT = 55
CHAT_RADIUS = 42
CHAT_SIDE_CHANGE_GAP = 24
CHAT_SAME_SIDE_GAP = 12
CHAT_SAFE_SPACE = 70


def _parse_hex_rgb(hex_str: str | None, default: tuple[int, int, int]) -> tuple[int, int, int]:
    if not hex_str or not isinstance(hex_str, str):
        return default
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        return default
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return default


def _find_unsupported_emoji(text: str) -> list[str]:
    unsupported: list[str] = []
    for ch in text:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF or cat in {"Cs", "Co"}:
            unsupported.append(ch)
    return list(dict.fromkeys(unsupported))


def _resolve_chat_font(size_px: int):
    from PIL import ImageFont

    env_font = os.environ.get("DUET_CHAT_FONT_PATH", "").strip()
    candidates: list[tuple[str, int]] = []
    if env_font:
        candidates.append((env_font, 0))
    # 1. Exact macOS Helvetica Neue Light (index 7) from duet-chat-renderer
    candidates.append(("/System/Library/Fonts/HelveticaNeue.ttc", 7))
    # 2. Windows clean light sans-serif fallbacks
    win_fonts = Path(r"C:\Windows\Fonts")
    candidates.extend(
        [
            (str(win_fonts / "HelveticaNeueLight.ttf"), 0),
            (str(win_fonts / "segoeuil.ttf"), 0),
            (str(win_fonts / "segoeui.ttf"), 0),
            (str(win_fonts / "arial.ttf"), 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
        ]
    )
    for path_str, idx in candidates:
        if Path(path_str).exists():
            try:
                return ImageFont.truetype(path_str, size_px, index=idx)
            except Exception:
                continue
    return ImageFont.load_default()


def _normalize_chat_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    raw_msgs = payload.get("messages")
    if not isinstance(raw_msgs, list) or not raw_msgs:
        raise ValueError("chat-log payload 必须包含非空 messages 数组")
    cleaned: list[dict[str, str]] = []
    for idx, m in enumerate(raw_msgs, start=1):
        if not isinstance(m, dict):
            raise ValueError(f"第 {idx} 条对话必须是对象")
        side_raw = str(m.get("side") or "").strip().lower()
        sender_raw = str(m.get("sender") or "").strip().lower()
        if side_raw in {"left", "right"}:
            side = side_raw
        elif sender_raw in {"me", "right", "self"}:
            side = "right"
        else:
            side = "left"
        text = " ".join(str(m.get("text") or "").split())
        if not text:
            raise ValueError(f"第 {idx} 条对话内容为空")
        bad = _find_unsupported_emoji(text)
        if bad:
            raise ValueError(
                f"duet-chat-renderer 校验失败：第 {idx} 条对话包含暂不支持的彩色 emoji/符号 {bad}，请改为纯文本"
            )
        cleaned.append({"side": side, "text": text})
    return cleaned


def render_duet_chat_png(
    payload: dict[str, Any],
    output_dir: Path,
    basename: str,
) -> tuple[Path, Path]:
    """Deterministic 4x LANCZOS Pillow renderer strictly following duet-chat-renderer/SKILL.md."""
    from PIL import Image, ImageDraw

    messages = _normalize_chat_messages(payload)
    theme = payload.get("theme") or {}
    primary_bubble = _parse_hex_rgb(theme.get("primary_bubble_color"), CHAT_DEFAULT_PRIMARY)
    incoming = _parse_hex_rgb(theme.get("secondary_bubble_color"), CHAT_INCOMING)

    width, height = CHAT_BASE_W * CHAT_SCALE, CHAT_BASE_H * CHAT_SCALE
    canvas = Image.new("RGB", (width, height), CHAT_BG)
    draw = ImageDraw.Draw(canvas)
    font = _resolve_chat_font(CHAT_FONT_SIZE * CHAT_SCALE)

    left_margin = CHAT_LEFT_MARGIN * CHAT_SCALE
    right_margin = CHAT_RIGHT_MARGIN * CHAT_SCALE
    max_bubble_w = CHAT_MAX_BUBBLE_WIDTH * CHAT_SCALE
    min_bubble_w = CHAT_MIN_BUBBLE_WIDTH * CHAT_SCALE
    pad_x = CHAT_PADDING_X * CHAT_SCALE
    pad_y = CHAT_PADDING_Y * CHAT_SCALE
    line_h = CHAT_LINE_HEIGHT * CHAT_SCALE
    radius = CHAT_RADIUS * CHAT_SCALE
    side_gap = CHAT_SIDE_CHANGE_GAP * CHAT_SCALE
    same_gap = CHAT_SAME_SIDE_GAP * CHAT_SCALE
    safe_space = CHAT_SAFE_SPACE * CHAT_SCALE

    def _text_w(s: str) -> int:
        box = draw.textbbox((0, 0), s, font=font)
        return int(box[2] - box[0])

    def _split_long(token: str, max_w: int) -> list[str]:
        parts: list[str] = []
        cur = ""
        for ch in token:
            cand = cur + ch
            if cur and _text_w(cand) > max_w:
                parts.append(cur)
                cur = ch
            else:
                cur = cand
        if cur:
            parts.append(cur)
        return parts

    def _wrap(text: str, max_w: int) -> list[str]:
        tokens: list[str] = []
        for word in text.split(" "):
            if _text_w(word) <= max_w:
                tokens.append(word)
            else:
                tokens.extend(_split_long(word, max_w))
        lines: list[str] = []
        cur = ""
        for tok in tokens:
            cand = tok if not cur else f"{cur} {tok}"
            if _text_w(cand) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = tok
        if cur:
            lines.append(cur)
        return lines

    layout = []
    y = safe_space
    prev_side = None
    for msg in messages:
        side, text = msg["side"], msg["text"]
        lines = _wrap(text, max_bubble_w - pad_x * 2)
        widest = max(_text_w(ln) for ln in lines)
        bw = min(max_bubble_w, max(min_bubble_w, widest + pad_x * 2))
        bh = max(88 * CHAT_SCALE, len(lines) * line_h + pad_y * 2 - 8 * CHAT_SCALE)
        if prev_side is not None:
            y += same_gap if prev_side == side else side_gap
        x = left_margin if side == "left" else width - right_margin - bw
        layout.append((side, lines, x, y, bw, bh))
        y += bh
        prev_side = side

    content_bottom = y + safe_space
    if content_bottom > height:
        overflow = round((content_bottom - height) / CHAT_SCALE)
        raise ValueError(
            f"对话总高度超出 1080x1350 画布 {overflow}px（duet-chat-renderer 禁止裁切），请精简对话或拆图"
        )
    top_offset = (height - content_bottom) // 2

    for side, lines, x, y_pos, bw, bh in layout:
        y_pos += top_offset
        fill = primary_bubble if side == "right" else incoming
        color = CHAT_TEXT_LIGHT if side == "right" else CHAT_TEXT_DARK
        draw.rounded_rectangle((x, y_pos, x + bw, y_pos + bh), radius=radius, fill=fill)

        block_h = len(lines) * line_h
        block_top = y_pos + (bh - block_h) / 2
        for i, ln in enumerate(lines):
            bbox = draw.textbbox((0, 0), ln, font=font)
            center_y = block_top + i * line_h + line_h / 2
            text_y = center_y - (bbox[1] + bbox[3]) / 2
            draw.text((x + pad_x, text_y), ln, font=font, fill=color)

    output_dir.mkdir(parents=True, exist_ok=True)
    preview_path = output_dir / f"{basename}.png"
    hires_path = output_dir / f"{basename}-4x.png"
    canvas.save(hires_path, format="PNG", optimize=True)
    preview = canvas.resize((CHAT_BASE_W, CHAT_BASE_H), Image.Resampling.LANCZOS)
    preview.save(preview_path, format="PNG", optimize=True)
    return preview_path, hires_path


def render_profile_card_png(
    payload: dict[str, Any],
    output_dir: Path,
    basename: str,
) -> Path:
    """Deterministic Pillow PNG renderer for profile-card (eliminates insecure HTML fallback S-04)."""
    from PIL import Image, ImageDraw

    width, height = 1080, 1350
    theme = payload.get("theme") or {}
    accent = _parse_hex_rgb(theme.get("accent_color"), CHAT_DEFAULT_PRIMARY)
    bg = (248, 247, 252)
    card_bg = (255, 255, 255)
    dark = (25, 25, 29)
    muted = (110, 110, 122)

    canvas = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(canvas)

    # Outer card
    draw.rounded_rectangle((64, 72, width - 64, height - 72), radius=48, fill=card_bg, outline=(230, 228, 240), width=3)
    # Header banner
    draw.rounded_rectangle((96, 108, width - 96, 340), radius=36, fill=accent)

    title_font = _resolve_chat_font(64)
    sub_font = _resolve_chat_font(34)
    body_font = _resolve_chat_font(36)
    tag_font = _resolve_chat_font(28)

    first_name = str(payload.get("first_name") or "Alex").strip()[:40]
    age = payload.get("age")
    header_text = f"{first_name}, {age}" if age else first_name
    draw.text((140, 168), header_text, font=title_font, fill=(255, 255, 255))

    subtitle = str(payload.get("location") or payload.get("bio") or "Dating Profile").strip()[:60]
    draw.text((140, 255), subtitle, font=sub_font, fill=(238, 234, 255))

    y = 390
    tags = [str(t).strip()[:28] for t in (payload.get("interest_tags") or []) if str(t).strip()][:6]
    if tags:
        tx = 112
        for tag in tags:
            box = draw.textbbox((0, 0), tag, font=tag_font)
            tw = int(box[2] - box[0]) + 44
            if tx + tw > width - 112:
                tx = 112
                y += 64
            draw.rounded_rectangle((tx, y, tx + tw, y + 50), radius=25, fill=(242, 241, 247))
            draw.text((tx + 22, y + 10), tag, font=tag_font, fill=dark)
            tx += tw + 16
        y += 88

    prompts = [p for p in (payload.get("prompts") or []) if isinstance(p, dict)][:3]
    for p in prompts:
        if y > height - 260:
            break
        q = str(p.get("question") or "").strip()[:90]
        a = str(p.get("answer") or "").strip()[:180]
        draw.rounded_rectangle((112, y, width - 112, y + 200), radius=28, fill=(248, 247, 252))
        draw.text((144, y + 26), q, font=tag_font, fill=muted)
        # Wrap answer cleanly across up to 3 lines
        words = a.split()
        lines: list[str] = []
        cur = ""
        for w in words:
            cand = w if not cur else f"{cur} {w}"
            if draw.textbbox((0, 0), cand, font=body_font)[2] <= (width - 288):
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        for idx, ln in enumerate(lines[:3]):
            draw.text((144, y + 72 + idx * 42), ln, font=body_font, fill=dark)
        y += 228

    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / f"{basename}.png"
    canvas.save(png_path, format="PNG", optimize=True)
    return png_path


class AssetRenderer:
    """Hardened PNG-only renderer: Pillow 4x LANCZOS for chat-log, Playwright or Pillow PNG for profile-card.

    Writes output via AssetStorage under `tenants/{tenant_id}/assets/{asset_id}.png` and returns a signed URL.
    HTML fallback is permanently disabled by default (closes S-04 and enables Threads IMAGE publishing).
    """

    def __init__(
        self,
        output_dir: Path | None = None,
        use_playwright: bool | None = None,
        *,
        tenant_id: str | None = None,
        storage: AssetStorage | None = None,
    ) -> None:
        self.output_dir = output_dir or Path(settings.rendered_assets_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.use_playwright = settings.enable_playwright_renderer if use_playwright is None else use_playwright
        self.tenant_id = tenant_id or DEFAULT_TENANT_ID
        self.storage = storage or AssetStorage(base_dir=self.output_dir)

    def render(
        self,
        asset_type: Literal["chat-log", "profile-card"],
        payload: dict[str, Any],
        *,
        tenant_id: str | None = None,
    ) -> str:
        eff_tid = tenant_id or self.tenant_id
        asset_id = f"{asset_type}-{uuid.uuid4().hex[:10]}"

        if asset_type == "chat-log":
            preview_path, _ = render_duet_chat_png(payload, self.output_dir, asset_id)
            png_bytes = preview_path.read_bytes()
            stored = self.storage.put_png(f"{asset_id}.png", png_bytes, tenant_id=eff_tid)
            return stored.url

        # profile-card: try Playwright first if enabled, else deterministic Pillow PNG (zero HTML fallback!)
        if self.use_playwright:
            template_path = TEMPLATES_DIR / f"{asset_type}.html"
            if template_path.exists():
                try:
                    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

                    png_path = self.output_dir / f"{asset_id}.png"
                    with sync_playwright() as p:
                        browser = p.chromium.launch()
                        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=2)
                        page.goto(template_path.as_uri())
                        page.evaluate("(data) => window.renderApp(data)", payload)
                        target = page.locator("#capture-target")
                        target.screenshot(path=str(png_path), type="png")
                        browser.close()
                    stored = self.storage.put_png(f"{asset_id}.png", png_path.read_bytes(), tenant_id=eff_tid)
                    return stored.url
                except Exception:
                    pass

        png_path = render_profile_card_png(payload, self.output_dir, asset_id)
        stored = self.storage.put_png(f"{asset_id}.png", png_path.read_bytes(), tenant_id=eff_tid)
        return stored.url
