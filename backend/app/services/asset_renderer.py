from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Literal

from app.core.config import settings

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"


class AssetRenderer:
    """Deterministic HTML/CSS -> PNG renderer (Playwright Chromium with HTML snapshot fallback)."""

    def __init__(self, output_dir: Path | None = None, use_playwright: bool | None = None) -> None:
        self.output_dir = output_dir or Path(settings.rendered_assets_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.use_playwright = settings.enable_playwright_renderer if use_playwright is None else use_playwright

    def render(self, asset_type: Literal["chat-log", "profile-card"], payload: dict[str, Any]) -> str:
        template_path = TEMPLATES_DIR / f"{asset_type}.html"
        if not template_path.exists():
            raise FileNotFoundError(f"Template not found: {template_path}")

        asset_id = f"{asset_type}-{uuid.uuid4().hex[:10]}"

        if self.use_playwright:
            try:
                from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

                png_path = self.output_dir / f"{asset_id}.png"
                with sync_playwright() as p:
                    browser = p.chromium.launch()
                    page = browser.new_page(viewport={"width": 750, "height": 1334}, device_scale_factor=2)
                    page.goto(template_path.as_uri())
                    page.evaluate("(data) => window.renderApp(data)", payload)
                    target = page.locator("#capture-target")
                    target.screenshot(path=str(png_path), type="png")
                    browser.close()
                return f"/assets/{png_path.name}"
            except Exception:
                # Fall back to deterministic HTML snapshot if Playwright/Chromium is unavailable
                pass

        html_source = template_path.read_text(encoding="utf-8")
        injected = html_source.replace(
            "<script>",
            f"<script>window.__INITIAL_PAYLOAD__ = {json.dumps(payload, ensure_ascii=False)};\n",
            1,
        )
        html_path = self.output_dir / f"{asset_id}.html"
        html_path.write_text(injected, encoding="utf-8")
        return f"/assets/{html_path.name}"
