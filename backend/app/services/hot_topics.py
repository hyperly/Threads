"""Multi-source Hot Topic Radar (Google Trends RSS, Wikimedia Top Pageviews, Manual) & Open-Meteo Weather.

All external fetches are non-blocking, timeout-guarded, and gracefully fall back when offline.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import html
import ipaddress
import logging
import re
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.autopilot import HotTopic
from app.models.platform import PlatformSetting

logger = logging.getLogger("threads.hot_topics")

# Hard redline keywords for automatic topic blocking (disasters, deaths, politics, war, crime, medical panic)
BLOCKED_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(shooting|massacre|murder|homicide|terrorist|terrorism|bombing|airstrike|war|invasion|"
        r"genocide|earthquake|tsunami|hurricane|wildfire|plane crash|fatal|dead at|dies at|obituary|"
        r"suicide|overdose|assault|indictment|lawsuit|election|trump|biden|harris|congress|senate|"
        r"democrat|republican|abortion|pandemic|outbreak|epidemic)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(枪击|谋杀|恐袭|战争|空袭|地震|空难|遇难|身亡|自杀|选举|政治|起诉|疫情)"),
)

CAUTION_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(boycott|controversy|scandal|strike|layoffs|recession|inflation)\b", re.IGNORECASE),
    re.compile(r"(争议|丑闻|罢工|裁员)"),
)

CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("sports", ("nba", "nfl", "mlb", "ufc", "super bowl", "world cup", "marathon", "tennis", "f1", "game", "playoffs")),
    ("entertainment", ("movie", "film", "album", "tour", "concert", "oscars", "grammy", "netflix", "trailer", "season")),
    ("tech", ("apple", "iphone", "ai", "openai", "google", "spotify", "app", "update", "design")),
    ("food_lifestyle", ("coffee", "matcha", "ramen", "restaurant", "recipe", "fashion", "bookstore", "autumn", "summer")),
]

# Built-in safe evergreen/seasonal demo topics for offline Windows 10 demos
DEMO_HOT_TOPICS: list[dict[str, str]] = [
    {
        "title": "Iced coffee in freezing weather debate",
        "summary": "People on social feeds debating why everyone still orders iced lattes when it is below 40F outside.",
        "category": "food_lifestyle",
    },
    {
        "title": "Weekend indie movie marathon trend",
        "summary": "Film fans sharing comfort-watch triple features for rainy weekends.",
        "category": "entertainment",
    },
    {
        "title": "Spotify listening habits & repeat song confession",
        "summary": "Everyone admitting to playing the exact same 3-minute song 28 times in a row while working.",
        "category": "entertainment",
    },
    {
        "title": "Local bookstore & print magazine comeback",
        "summary": "Gen-Z and millennial readers trading doomscrolling for analog paperbacks and neighborhood bookshops.",
        "category": "food_lifestyle",
    },
    {
        "title": "Late-night gym & combat sports boom",
        "summary": "More city professionals swapping happy hours for evening boxing, muay thai, and bouldering sessions.",
        "category": "sports",
    },
]

# Simple timezone/city -> (lat, lon, city_label) map for Open-Meteo weather lookup
CITY_COORDS: dict[str, tuple[float, float, str]] = {
    "america/new_york": (40.7128, -74.0060, "New York"),
    "brooklyn": (40.6782, -73.9442, "Brooklyn"),
    "new york": (40.7128, -74.0060, "New York"),
    "nyc": (40.7128, -74.0060, "NYC"),
    "america/los_angeles": (34.0522, -118.2437, "Los Angeles"),
    "los angeles": (34.0522, -118.2437, "Los Angeles"),
    "america/chicago": (41.8781, -87.6298, "Chicago"),
    "chicago": (41.8781, -87.6298, "Chicago"),
    "austin": (30.2672, -97.7431, "Austin"),
    "seattle": (47.6062, -122.3321, "Seattle"),
    "europe/london": (51.5072, -0.1276, "London"),
    "london": (51.5072, -0.1276, "London"),
    "asia/tokyo": (35.6762, 139.6503, "Tokyo"),
    "tokyo": (35.6762, 139.6503, "Tokyo"),
    "asia/taipei": (25.0330, 121.5654, "Taipei"),
    "asia/shanghai": (31.2304, 121.4737, "Shanghai"),
}

_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_WEATHER_TTL_SECONDS = 3 * 3600

BUILTIN_HOT_TOPIC_SOURCES: list[dict[str, str]] = [
    {
        "key": "google_trends",
        "name": "Google Trends 每日热搜 RSS",
        "url_template": "https://trends.google.com/trending/rss?geo={market}",
        "description": "按所选市场（US/CA/GB/AU/SG 等）拉取 Google Trends 公开实时热搜榜，免费免密钥。",
    },
    {
        "key": "wikimedia",
        "name": "Wikimedia 维基热门词条",
        "url_template": "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{YYYY/MM/DD}",
        "description": "拉取英文维基过去 24 小时访问量最高的文化/娱乐/生活热门词条（适用于 US/GB 等英语市场）。",
    },
    {
        "key": "demo_fallback",
        "name": "离线演示热点兜底",
        "url_template": "builtin://demo-hot-topics",
        "description": "仅在无法连接外部网络且当前热点不足 3 条时启用，保证离线/演示环境可用。",
    },
]

DEFAULT_HOT_TOPIC_SOURCES: dict[str, Any] = {
    "google_trends_enabled": True,
    "wikimedia_enabled": True,
    "demo_fallback_enabled": True,
    "custom_rss_feeds": [],
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _sources_setting_key(workspace_id: str | None) -> str:
    ws = (workspace_id or "ws_default").strip() or "ws_default"
    raw = f"hot_topic_sources:{ws}"
    if len(raw) <= 64:
        return raw
    digest = hashlib.sha256(ws.encode("utf-8")).hexdigest()[:24]
    return f"hot_topic_sources:{digest}"


def validate_custom_rss_url(url: str) -> str:
    """Validate an RSS/Atom feed URL and block SSRF targets (localhost, private/link-local IPs)."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("RSS 源地址不能为空")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("仅支持 http:// 或 https:// 开头的公开 RSS / Atom 地址")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("RSS 地址缺少有效域名")
    if host in {"localhost", "localhost.localdomain", "0.0.0.0"} or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("出于安全限制，不允许配置本地或内网地址作为热点源")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("出于安全限制，不允许配置内网或保留 IP 地址作为热点源")
    except ValueError as exc:
        # Not an IP literal (normal domain name) — only re-raise if it was our own validation error
        if "安全限制" in str(exc):
            raise
    return cleaned


def get_hot_topic_sources_config(db: Session, workspace_id: str | None = None) -> dict[str, Any]:
    """Read workspace-scoped hot-topic source configuration from platform_settings."""
    key = _sources_setting_key(workspace_id)
    row = db.get(PlatformSetting, key)
    stored = dict(row.value or {}) if row else {}
    cfg = {
        "google_trends_enabled": bool(stored.get("google_trends_enabled", True)),
        "wikimedia_enabled": bool(stored.get("wikimedia_enabled", True)),
        "demo_fallback_enabled": bool(stored.get("demo_fallback_enabled", True)),
        "custom_rss_feeds": [
            f for f in (stored.get("custom_rss_feeds") or []) if isinstance(f, dict) and f.get("url")
        ],
    }
    return {
        **cfg,
        "builtin_sources": BUILTIN_HOT_TOPIC_SOURCES,
        "updated_by": row.updated_by if row else None,
        "updated_at": row.updated_at.isoformat() if (row and row.updated_at) else None,
    }


def save_hot_topic_sources_config(
    db: Session,
    *,
    workspace_id: str | None,
    google_trends_enabled: bool,
    wikimedia_enabled: bool,
    demo_fallback_enabled: bool,
    custom_rss_feeds: list[dict[str, Any]],
    updated_by: str = "operator",
) -> dict[str, Any]:
    """Validate and persist workspace hot-topic source configuration."""
    normalized_feeds: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for raw in (custom_rss_feeds or [])[:20]:
        url = validate_custom_rss_url(str(raw.get("url") or ""))
        if url.lower() in seen_urls:
            continue
        seen_urls.add(url.lower())
        name = str(raw.get("name") or "").strip()[:40] or (urllib.parse.urlparse(url).hostname or "Custom RSS")
        mkt = str(raw.get("market") or "ALL").strip().upper()[:16] or "ALL"
        normalized_feeds.append(
            {
                "id": str(raw.get("id") or f"rss_{uuid.uuid4().hex[:8]}"),
                "name": name,
                "url": url,
                "market": mkt,
                "enabled": bool(raw.get("enabled", True)),
            }
        )

    payload = {
        "google_trends_enabled": bool(google_trends_enabled),
        "wikimedia_enabled": bool(wikimedia_enabled),
        "demo_fallback_enabled": bool(demo_fallback_enabled),
        "custom_rss_feeds": normalized_feeds,
    }
    key = _sources_setting_key(workspace_id)
    row = db.get(PlatformSetting, key)
    if row is None:
        row = PlatformSetting(key=key, value=payload, updated_by=updated_by)
        db.add(row)
    else:
        row.value = payload
        row.updated_by = updated_by
    db.commit()
    db.refresh(row)
    return get_hot_topic_sources_config(db, workspace_id)


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = _HTML_TAG_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_custom_rss_feed(feed: dict[str, Any], *, limit: int = 8, timeout: float = 6.0) -> list[dict[str, Any]]:
    """Fetch a user-configured public RSS 2.0 or Atom feed."""
    url = str(feed.get("url") or "").strip()
    name = str(feed.get("name") or "Custom RSS").strip()
    if not url:
        return []
    try:
        validate_custom_rss_url(url)
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "ThreadsContentCore/0.4 (HotTopicRadar)"})
            if resp.status_code >= 400:
                return []
        root = ET.fromstring(resp.text)
    except Exception as exc:
        logger.info("Custom RSS feed unavailable (%s): %s", name, exc)
        return []

    source_tag = f"rss:{name[:24]}"
    items: list[dict[str, Any]] = []

    # 1) Standard RSS <item>
    rss_items = root.findall(".//item")
    if rss_items:
        for item in rss_items[:limit]:
            title = _strip_html(item.findtext("title") or "")
            if not title:
                continue
            desc = _strip_html(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip() or None
            items.append(
                {
                    "source": source_tag,
                    "title": title[:240],
                    "summary": (desc or f"来自自定义源「{name}」")[:400],
                    "source_url": link,
                    "is_workspace_private": True,
                }
            )
        return items

    # 2) Atom <entry> (used by Reddit .rss, YouTube feeds, etc.)
    for entry in root.iter():
        if not entry.tag.endswith("entry"):
            continue
        title = ""
        summary = ""
        link = None
        for child in entry:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "title" and child.text:
                title = _strip_html(child.text)
            elif tag in {"summary", "content"} and child.text and not summary:
                summary = _strip_html(child.text)
            elif tag == "link" and not link:
                link = (child.attrib.get("href") or child.text or "").strip() or None
        if not title:
            continue
        items.append(
            {
                "source": source_tag,
                "title": title[:240],
                "summary": (summary or f"来自自定义源「{name}」")[:400],
                "source_url": link,
                "is_workspace_private": True,
            }
        )
        if len(items) >= limit:
            break
    return items


def classify_topic_safety(title: str, summary: str = "") -> tuple[str, str]:
    """Return (safety_level, category) where safety_level is safe | caution | blocked."""
    text = f"{title} {summary}".strip()
    for pat in BLOCKED_TOPIC_PATTERNS:
        if pat.search(text):
            return "blocked", "sensitive"
    safety = "safe"
    for pat in CAUTION_TOPIC_PATTERNS:
        if pat.search(text):
            safety = "caution"
            break
    lower = text.lower()
    category = "culture"
    for cat, kws in CATEGORY_KEYWORDS:
        if any(k in lower for k in kws):
            category = cat
            break
    return safety, category


def fetch_google_trends_rss(market: str = "US", *, limit: int = 10, timeout: float = 6.0) -> list[dict[str, Any]]:
    """Fetch public Google Trends daily RSS feed (`trends.google.com/trending/rss?geo=US`)."""
    geo = (market or "US").strip().upper()
    if geo == "UK":
        geo = "GB"
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "ThreadsContentCore/0.4"})
            if resp.status_code >= 400:
                return []
        root = ET.fromstring(resp.text)
    except Exception as exc:
        logger.info("Google Trends RSS unavailable (%s): %s", geo, exc)
        return []

    items: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        desc = (item.findtext("description") or "").strip()
        link = (item.findtext("link") or "").strip() or None
        # Also pick up ht:news_item_title if present
        news_titles = [
            (el.text or "").strip()
            for el in item.iter()
            if el.tag.endswith("news_item_title") and (el.text or "").strip()
        ]
        summary = " · ".join(news_titles[:2]) if news_titles else desc[:260]
        items.append(
            {
                "source": "google_trends",
                "title": title[:240],
                "summary": summary[:400],
                "source_url": link,
            }
        )
    return items


def fetch_wikimedia_top_topics(*, limit: int = 8, timeout: float = 6.0) -> list[dict[str, Any]]:
    """Fetch yesterday's top viewed English Wikipedia pages via official Wikimedia Pageviews API."""
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y/%m/%d")
    url = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{yesterday}"
    skip_prefixes = ("Main_Page", "Special:", "Portal:", "Wikipedia:", "File:", "Help:", "Category:", "Talk:")
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "ThreadsContentCore/0.4 (contact@threads-core.local)"})
            if resp.status_code >= 400:
                return []
            data = resp.json()
    except Exception as exc:
        logger.info("Wikimedia top pageviews unavailable: %s", exc)
        return []

    articles = (((data.get("items") or [{}])[0]).get("articles") or []) if isinstance(data, dict) else []
    out: list[dict[str, Any]] = []
    for art in articles:
        raw_title = str(art.get("article") or "").strip()
        if not raw_title or any(raw_title.startswith(p) for p in skip_prefixes):
            continue
        clean = raw_title.replace("_", " ")
        views = int(art.get("views") or 0)
        out.append(
            {
                "source": "wikimedia",
                "title": clean[:240],
                "summary": f"Trending English Wikipedia topic ({views:,} views in 24h).",
                "source_url": f"https://en.wikipedia.org/wiki/{raw_title}",
            }
        )
        if len(out) >= limit:
            break
    return out


def refresh_hot_topics(
    db: Session,
    *,
    market: str = "US",
    include_demo_fallback: bool = True,
    now: datetime | None = None,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Refresh trending topics from enabled built-in & custom RSS feeds (with optional demo fallback), filtering redlines."""
    now = now or datetime.now(timezone.utc)
    mkt = (market or "US").strip().upper()
    src_cfg = get_hot_topic_sources_config(db, workspace_id)

    # 1. Expire stale topics
    active_rows = list(
        db.scalars(
            select(HotTopic).where(
                HotTopic.market == mkt,
                HotTopic.status.in_(("active", "approved")),
            )
        ).all()
    )
    expired_count = 0
    existing_titles: set[str] = set()
    for row in active_rows:
        exp = row.expires_at
        if exp is not None:
            exp_utc = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
            if exp_utc <= now:
                row.status = "expired"
                expired_count += 1
                continue
        existing_titles.add(row.title.strip().lower())

    # 2. Fetch enabled external sources
    fetched: list[dict[str, Any]] = []
    sources_used: list[str] = []
    if src_cfg["google_trends_enabled"]:
        gt = fetch_google_trends_rss(mkt, limit=10)
        if gt:
            fetched.extend(gt)
            sources_used.append("google_trends")
    if src_cfg["wikimedia_enabled"] and mkt in {"US", "UK", "GB", "GLOBAL"}:
        wm = fetch_wikimedia_top_topics(limit=8)
        if wm:
            fetched.extend(wm)
            sources_used.append("wikimedia")

    for feed in src_cfg["custom_rss_feeds"]:
        if not feed.get("enabled", True):
            continue
        feed_mkt = str(feed.get("market") or "ALL").strip().upper()
        if feed_mkt not in {"ALL", mkt}:
            continue
        custom_items = fetch_custom_rss_feed(feed, limit=8)
        if custom_items:
            fetched.extend(custom_items)
            sources_used.append(f"rss:{feed.get('name', 'custom')}")

    # Offline demo fallback when enabled, no live feeds reachable, and pool has < 3 active safe topics
    active_safe_count = sum(1 for r in active_rows if r.status in {"active", "approved"} and r.safety_level != "blocked")
    if not fetched and include_demo_fallback and src_cfg["demo_fallback_enabled"] and active_safe_count < 3:
        for d in DEMO_HOT_TOPICS:
            fetched.append({"source": "demo", "title": d["title"], "summary": d["summary"], "source_url": None})
        sources_used.append("demo")

    added = 0
    blocked_added = 0
    skipped_dup = 0
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        for item in fetched:
            norm = item["title"].strip().lower()
            if not norm or norm in existing_titles:
                skipped_dup += 1
                continue
            existing_titles.add(norm)
            safety, category = classify_topic_safety(item["title"], item.get("summary") or "")
            status = "blocked" if safety == "blocked" else "active"
            if status == "blocked":
                blocked_added += 1
            else:
                added += 1
            is_private = bool(item.get("is_workspace_private")) and bool(tenant_id and workspace_id)
            db.add(
                HotTopic(
                    tenant_id=tenant_id if is_private else None,
                    workspace_id=workspace_id if is_private else None,
                    market=mkt,
                    source=item["source"][:32],
                    title=item["title"],
                    summary=item.get("summary") or "",
                    source_url=item.get("source_url"),
                    category=category,
                    safety_level=safety,
                    status=status,
                    first_seen_at=now,
                    expires_at=now + timedelta(hours=36),
                )
            )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    return {
        "market": mkt,
        "sources_used": sources_used,
        "added_active": added,
        "added_blocked": blocked_added,
        "inserted": added + blocked_added,
        "skipped": skipped_dup,
        "expired": expired_count,
    }


def fetch_city_weather(city_or_tz: str | None, *, timeout: float = 4.0) -> dict[str, Any] | None:
    """Fetch current weather summary via free Open-Meteo API (global, zero API key, 3h cache)."""
    key = (city_or_tz or "America/New_York").strip().lower()
    coords = None
    for k, val in CITY_COORDS.items():
        if k in key:
            coords = val
            break
    if coords is None:
        return None

    lat, lon, city_label = coords
    cache_key = f"{lat:.2f},{lon:.2f}"
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and (time.monotonic() - cached[0]) < _WEATHER_TTL_SECONDS:
        return cached[1]

    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,weather_code&temperature_unit=fahrenheit"
    )
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            if resp.status_code >= 400:
                return None
            cur = (resp.json() or {}).get("current") or {}
    except Exception:
        return None

    temp_f = cur.get("temperature_2m")
    wcode = int(cur.get("weather_code") or 0)
    if wcode == 0:
        cond = "clear"
    elif wcode in {1, 2, 3}:
        cond = "cloudy"
    elif wcode in {45, 48}:
        cond = "foggy"
    elif wcode in {51, 53, 55, 61, 63, 65, 80, 81, 82}:
        cond = "rainy"
    elif wcode in {71, 73, 75, 77, 85, 86}:
        cond = "snowy"
    elif wcode in {95, 96, 99}:
        cond = "stormy"
    else:
        cond = "mild"

    info = {
        "city": city_label,
        "temp_f": round(float(temp_f), 1) if temp_f is not None else None,
        "condition": cond,
        "summary": f"{city_label}: {cond}" + (f" ({round(float(temp_f))}°F)" if temp_f is not None else ""),
    }
    _WEATHER_CACHE[cache_key] = (time.monotonic(), info)
    return info
