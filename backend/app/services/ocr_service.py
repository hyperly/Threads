"""Multi-engine Image OCR service for extracting hot-topic text from uploaded screenshots.

Engine priority:
1. Windows built-in WinRT OCR (`Windows.Media.Ocr.OcrEngine`) — 100% offline on Windows 10/11, ZH + EN.
2. Optional local Python OCR libraries (`rapidocr_onnxruntime` or `pytesseract`) if installed.
3. Optional Vision LLM fallback (OpenAI / Anthropic / Azure configured via tenant LLM Gateway).
"""

from __future__ import annotations

import base64
import io
import logging
import os
import platform
import re
import subprocess
import tempfile
from typing import Any

import httpx
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.services.hot_topics import classify_topic_safety

logger = logging.getLogger("threads.ocr")

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB

# PowerShell helper using Windows 10/11 built-in WinRT OCR engine
_WINRT_OCR_PS_SCRIPT = r"""
param([string]$ImgPath, [string]$LangTag = "")
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
[void][Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]

function Await($WinRtTask, $ResultType) {
    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(20000) | Out-Null
    return $netTask.Result
}

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = $null
    if ($LangTag -and $LangTag.Trim() -ne "") {
        try {
            $langObj = [Windows.Globalization.Language]::new($LangTag.Trim())
            if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($langObj)) {
                $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langObj)
            }
        } catch {}
    }
    if ($null -eq $engine) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }
    if ($null -eq $engine) {
        $avail = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
        if ($avail -and $avail.Count -gt 0) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($avail[0])
        }
    }
    if ($null -eq $engine) {
        Write-Error "NO_OCR_LANGUAGE_PACK"
        exit 2
    }
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $result.Lines) {
        if ($line.Text) {
            Write-Output $line.Text
        }
    }
} finally {
    $stream.Dispose()
}
"""

_UI_NOISE_RE = re.compile(
    r"^(?:\d{1,2}:\d{2}(?:\s*[AP]M)?|5G|4G|LTE|Wi-?Fi|\d{1,3}%|[•·|/\-_=+<>]+)$",
    re.IGNORECASE,
)


def decode_and_normalize_image(image_base64: str) -> tuple[bytes, str]:
    """Validate and decode a base64 image or data URL; return normalized PNG bytes & media type."""
    raw_str = (image_base64 or "").strip()
    if not raw_str:
        raise ValueError("请上传图片内容")

    if raw_str.startswith("data:"):
        parts = raw_str.split(",", 1)
        if len(parts) != 2:
            raise ValueError("无效的图片 Data URL 格式")
        raw_str = parts[1].strip()

    try:
        raw_bytes = base64.b64decode(raw_str, validate=True)
    except Exception as exc:
        raise ValueError("图片 Base64 解码失败") from exc

    if len(raw_bytes) == 0:
        raise ValueError("上传图片为空")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("图片体积超过 8MB 上限，请压缩后再上传")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            w, h = img.size
            if w < 16 or h < 16:
                raise ValueError("图片尺寸过小，无法进行文字识别")
            # Upscale small screenshots for sharper OCR, cap huge images at 2200px
            max_dim = max(w, h)
            if max_dim < 900:
                scale = min(2.0, 900.0 / max_dim)
                img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            elif max_dim > 2200:
                scale = 2200.0 / max_dim
                img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue(), "image/png"
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("不支持的图片格式，请上传 PNG、JPG 或 WEBP 截图") from exc


def _ocr_via_windows_winrt(png_bytes: bytes, language: str = "") -> list[str] | None:
    if platform.system().lower() != "windows":
        return None

    img_path = ""
    ps_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf_img:
            tf_img.write(png_bytes)
            img_path = tf_img.name
        with tempfile.NamedTemporaryFile(suffix=".ps1", mode="w", encoding="utf-8", delete=False) as tf_ps:
            tf_ps.write(_WINRT_OCR_PS_SCRIPT)
            ps_path = tf_ps.name

        cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            ps_path,
            img_path,
        ]
        if language:
            cmd.append(language)

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        if proc.returncode != 0:
            logger.info("Windows WinRT OCR returned %s: %s", proc.returncode, (proc.stderr or "")[:240])
            return None

        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
        return lines
    except Exception as exc:
        logger.info("Windows WinRT OCR unavailable: %s", exc)
        return None
    finally:
        for p in (img_path, ps_path):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def _ocr_via_rapidocr(png_bytes: bytes) -> list[str] | None:
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        engine = RapidOCR()
        result, _ = engine(png_bytes)
        if not result:
            return []
        return [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
    except Exception as exc:
        logger.info("RapidOCR failed: %s", exc)
        return None


def _ocr_via_pytesseract(png_bytes: bytes) -> list[str] | None:
    try:
        import pytesseract  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        with Image.open(io.BytesIO(png_bytes)) as img:
            text = pytesseract.image_to_string(img, lang="chi_sim+eng")
        return [ln.strip() for ln in text.splitlines() if ln.strip()]
    except Exception as exc:
        logger.info("pytesseract failed: %s", exc)
        return None


def _ocr_via_vision_llm(db: Session | None, png_bytes: bytes) -> list[str] | None:
    if db is None:
        return None
    try:
        from app.services.llm_gateway import resolve_tenant_llm_route

        route = resolve_tenant_llm_route(db)
        if not route.api_key or route.provider not in {"openai", "azure"}:
            return None
        b64 = base64.b64encode(png_bytes).decode("ascii")
        url = f"{route.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": route.model,
            "temperature": 0.1,
            "max_tokens": 500,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Extract the readable text from this screenshot cleanly line by line. "
                                "Put the main headline/topic on the first line, followed by key context lines. "
                                "Output plain text lines only, no markdown fences."
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {route.api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code >= 400:
                return None
            content = (((resp.json() or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            return [ln.strip() for ln in str(content).splitlines() if ln.strip()]
    except Exception as exc:
        logger.info("Vision LLM OCR fallback skipped/failed: %s", exc)
        return None


def structure_ocr_lines_to_hot_topic(lines: list[str]) -> tuple[str, str]:
    """Turn raw OCR lines into a concise (suggested_title, suggested_summary) pair."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in lines:
        line = re.sub(r"\s+", " ", raw).strip()
        # Windows WinRT OCR inserts spaces between CJK characters; collapse CJK-to-CJK spaces cleanly
        line = re.sub(r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])", "", line)
        if len(line) < 2 or _UI_NOISE_RE.match(line):
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(line)

    if not cleaned:
        return "", ""

    # Prefer the first substantive line (>= 4 chars) as the headline
    title_idx = 0
    for i, ln in enumerate(cleaned[:4]):
        if len(ln) >= 4:
            title_idx = i
            break

    title = cleaned[title_idx][:200].strip()
    rest = [ln for idx, ln in enumerate(cleaned) if idx != title_idx]
    summary = " · ".join(rest)[:450].strip()
    return title, summary


def recognize_hot_topic_from_image(
    image_base64: str,
    *,
    db: Session | None = None,
    language: str = "",
) -> dict[str, Any]:
    """Decode an uploaded screenshot and run OCR to propose a hot-topic title & summary."""
    png_bytes, _mime = decode_and_normalize_image(image_base64)

    engine_used = ""
    lines: list[str] | None = None

    for name, fn in (
        ("windows_winrt_ocr", lambda: _ocr_via_windows_winrt(png_bytes, language=language)),
        ("rapidocr", lambda: _ocr_via_rapidocr(png_bytes)),
        ("pytesseract", lambda: _ocr_via_pytesseract(png_bytes)),
        ("vision_llm", lambda: _ocr_via_vision_llm(db, png_bytes)),
    ):
        res = fn()
        if res is not None:
            engine_used = name
            lines = res
            if res:
                break

    if lines is None:
        raise RuntimeError(
            "当前运行环境未检测到可用的 OCR 引擎（Windows 需系统 OCR 语言包，Linux 可安装 rapidocr-onnxruntime 或在 LLM 网关配置 OpenAI 视觉模型）"
        )

    raw_text = "\n".join(lines).strip()
    suggested_title, suggested_summary = structure_ocr_lines_to_hot_topic(lines)
    safety_level, category = (
        classify_topic_safety(suggested_title, suggested_summary)
        if suggested_title
        else ("safe", "culture")
    )
    return {
        "engine": engine_used,
        "raw_text": raw_text,
        "lines": lines,
        "suggested_title": suggested_title,
        "suggested_summary": suggested_summary,
        "safety_level": safety_level,
        "category": category,
    }
