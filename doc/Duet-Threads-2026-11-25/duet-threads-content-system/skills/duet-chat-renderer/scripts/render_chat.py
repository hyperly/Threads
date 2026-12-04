#!/usr/bin/env python3
"""Render finalized dialogue as deterministic Duet-style chat bubbles."""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SCALE = 4
BASE_W, BASE_H = 1080, 1350
BG = (255, 255, 255)
PURPLE = (119, 66, 234)
INCOMING = (242, 241, 247)
TEXT_DARK = (25, 25, 29)
TEXT_LIGHT = (255, 255, 255)

FONT_PATH = "/System/Library/Fonts/HelveticaNeue.ttc"
FONT_INDEX = 7
FONT_SIZE = 43

LEFT_MARGIN = 52
RIGHT_MARGIN = 52
MAX_BUBBLE_WIDTH = 790
MIN_BUBBLE_WIDTH = 154
PADDING_X = 36
PADDING_Y = 24
LINE_HEIGHT = 55
RADIUS = 42
SIDE_CHANGE_GAP = 24
SAME_SIDE_GAP = 12
TOP_BOTTOM_SAFE_SPACE = 70


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render JSON dialogue as Duet chat bubbles."
    )
    parser.add_argument("--input", required=True, type=Path, help="Dialogue JSON path")
    parser.add_argument(
        "--output-dir", required=True, type=Path, help="Directory for PNG outputs"
    )
    parser.add_argument(
        "--name", default="duet-chat", help="Output basename without extension"
    )
    return parser.parse_args()


def load_messages(path: Path) -> list[dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Input file does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc

    messages = data.get("messages") if isinstance(data, dict) else None
    if not isinstance(messages, list) or not messages:
        raise ValueError("Input must contain a non-empty 'messages' array")

    cleaned: list[dict[str, str]] = []
    for index, message in enumerate(messages, start=1):
        if not isinstance(message, dict):
            raise ValueError(f"Message {index} must be an object")
        side = message.get("side")
        text = message.get("text")
        if side not in {"left", "right"}:
            raise ValueError(f"Message {index} side must be 'left' or 'right'")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Message {index} text must be non-empty")
        normalized = " ".join(text.split())
        unsupported = find_unsupported_characters(normalized)
        if unsupported:
            visible = " ".join(repr(char) for char in unsupported)
            raise ValueError(
                f"Message {index} contains unsupported emoji/symbols: {visible}. "
                "Use plain text in the stable renderer."
            )
        cleaned.append({"side": side, "text": normalized})
    return cleaned


def find_unsupported_characters(text: str) -> list[str]:
    unsupported: list[str] = []
    for char in text:
        codepoint = ord(char)
        category = unicodedata.category(char)
        if (
            0x1F000 <= codepoint <= 0x1FAFF
            or 0x2600 <= codepoint <= 0x27BF
            or category in {"Cs", "Co"}
        ):
            unsupported.append(char)
    return list(dict.fromkeys(unsupported))


def split_long_token(draw: ImageDraw.ImageDraw, token: str, font, max_width: int) -> list[str]:
    parts: list[str] = []
    current = ""
    for char in token:
        candidate = current + char
        if current and text_width(draw, candidate, font) > max_width:
            parts.append(current)
            current = char
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def text_width(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    tokens: list[str] = []
    for word in text.split(" "):
        if text_width(draw, word, font) <= max_width:
            tokens.append(word)
        else:
            tokens.extend(split_long_token(draw, word, font, max_width))

    lines: list[str] = []
    current = ""
    for token in tokens:
        candidate = token if not current else f"{current} {token}"
        if text_width(draw, candidate, font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = token
    if current:
        lines.append(current)
    return lines


def render(messages: list[dict[str, str]], output_dir: Path, name: str) -> tuple[Path, Path]:
    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError("--name must be a simple filename without a path")
    if not Path(FONT_PATH).exists():
        raise ValueError(f"Required font is missing: {FONT_PATH}")

    width, height = BASE_W * SCALE, BASE_H * SCALE
    canvas = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE * SCALE, index=FONT_INDEX)

    left_margin = LEFT_MARGIN * SCALE
    right_margin = RIGHT_MARGIN * SCALE
    max_bubble_width = MAX_BUBBLE_WIDTH * SCALE
    min_bubble_width = MIN_BUBBLE_WIDTH * SCALE
    padding_x = PADDING_X * SCALE
    padding_y = PADDING_Y * SCALE
    line_height = LINE_HEIGHT * SCALE
    radius = RADIUS * SCALE
    side_change_gap = SIDE_CHANGE_GAP * SCALE
    same_side_gap = SAME_SIDE_GAP * SCALE
    safe_space = TOP_BOTTOM_SAFE_SPACE * SCALE

    layout = []
    y = safe_space
    previous_side = None
    for message in messages:
        side, text = message["side"], message["text"]
        lines = wrap_text(draw, text, font, max_bubble_width - padding_x * 2)
        widest = max(text_width(draw, line, font) for line in lines)
        bubble_width = min(max_bubble_width, max(min_bubble_width, widest + padding_x * 2))
        bubble_height = max(
            88 * SCALE,
            len(lines) * line_height + padding_y * 2 - 8 * SCALE,
        )
        if previous_side is not None:
            y += same_side_gap if previous_side == side else side_change_gap
        x = left_margin if side == "left" else width - right_margin - bubble_width
        layout.append((side, lines, x, y, bubble_width, bubble_height))
        y += bubble_height
        previous_side = side

    content_bottom = y + safe_space
    if content_bottom > height:
        overflow = round((content_bottom - height) / SCALE)
        raise ValueError(
            f"Dialogue is {overflow}px too tall for the 1080x1350 canvas. "
            "Shorten the dialogue or split it into multiple images."
        )
    top_offset = (height - content_bottom) // 2

    for side, lines, x, y, bubble_width, bubble_height in layout:
        y += top_offset
        fill = PURPLE if side == "right" else INCOMING
        color = TEXT_LIGHT if side == "right" else TEXT_DARK
        draw.rounded_rectangle(
            (x, y, x + bubble_width, y + bubble_height), radius=radius, fill=fill
        )

        block_height = len(lines) * line_height
        block_top = y + (bubble_height - block_height) / 2
        for index, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            target_center_y = block_top + index * line_height + line_height / 2
            text_y = target_center_y - (bbox[1] + bbox[3]) / 2
            draw.text((x + padding_x, text_y), line, font=font, fill=color)

    output_dir.mkdir(parents=True, exist_ok=True)
    preview_path = output_dir / f"{name}.png"
    hires_path = output_dir / f"{name}-4x.png"
    canvas.save(hires_path, format="PNG", optimize=True)
    preview = canvas.resize((BASE_W, BASE_H), Image.Resampling.LANCZOS)
    preview.save(preview_path, format="PNG", optimize=True)
    return preview_path, hires_path


def main() -> int:
    args = parse_args()
    try:
        messages = load_messages(args.input)
        preview_path, hires_path = render(messages, args.output_dir, args.name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(preview_path.resolve())
    print(hires_path.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
