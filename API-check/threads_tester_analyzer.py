#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Threads 测试者（Threads Tester）数据读取与分析工具
=================================================

依据 Meta 官方文档实现：
  * Get Started            https://developers.facebook.com/documentation/threads/get-started
  * Get Access Tokens      .../threads/get-started/get-access-tokens-and-permissions
  * Long-Lived Tokens      .../threads/get-started/long-lived-tokens
  * Profiles               .../threads/threads-profiles
  * Retrieve User Posts    .../threads/retrieve-and-discover-posts/retrieve-posts
  * Insights               .../threads/insights

功能：
  1. auth     走 OAuth 授权窗口，让 "Threads 测试者" 授权，拿到 short-lived token
              并自动换成 60 天有效的 long-lived token。
  2. analyze  读取该测试者的主页资料、帖子列表、帖子级洞察、账号级洞察，
              做统计分析并输出 Markdown 报告 / CSV / 原始 JSON。
  3. refresh  刷新 long-lived token（若距上次刷新 >= 24 小时）。
  4. demo     用内置样例数据跑通完整分析流程，不需要网络和密钥，用来验证环境。

依赖：仅使用 Python 标准库（Python 3.8+），无需 pip install。

典型用法：
  # 1) 让测试者授权（会自动打开浏览器并在本地接收回调）
  python threads_tester_analyzer.py auth --client-id <THREADS_APP_ID> --client-secret <APP_SECRET>

  # 2) 读取并分析该测试者的数据
  python threads_tester_analyzer.py analyze

  # 已有 token 时（例如从 Graph API Explorer 复制）
  python threads_tester_analyzer.py analyze --access-token THQW...

  # 验证脚本本身是否可用（离线）
  python threads_tester_analyzer.py demo
"""

from __future__ import annotations

import argparse
import csv
import ipaddress
import json
import os
import re
import ssl
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# 常量：端点与字段（严格对应官方文档）
# --------------------------------------------------------------------------

GRAPH_HOST = "https://graph.threads.net"          # 业务接口
GRAPH_HOST_OAUTH = "https://graph.threads.com"    # OAuth 换 token 接口
API_VERSION = "v1.0"
AUTHORIZE_URL = "https://threads.com/oauth/authorize"

DEFAULT_SCOPES = "threads_basic,threads_manage_insights"
# threads_basic            所有接口都必需
# threads_manage_insights  GET insights 接口必需（帖子级 + 账号级洞察）
# threads_read_replies     如需读取回复内容再额外加上

PROFILE_FIELDS = (
    "id,username,name,threads_profile_picture_url,threads_biography,is_verified"
)

POST_FIELDS = (
    "id,media_product_type,media_type,media_url,permalink,owner,username,text,"
    "topic_tag,timestamp,shortcode,thumbnail_url,children,is_quote_post,"
    "link_attachment_url,alt_text"
)

# 帖子级洞察指标（沿用文档里的 6 个 lifetime 指标）
MEDIA_METRICS = "views,likes,replies,reposts,quotes,shares"

# 账号级洞察指标
USER_METRICS_DEFAULT = "views,likes,replies,reposts,quotes,clicks,followers_count"

# 文档规定：账号级洞察 since 不能早于 2024-04-13（Unix 1712991600）
INSIGHTS_EARLIEST_TS = 1712991600

TOKEN_FILE = ".threads_token.json"

USER_AGENT = "threads-tester-analyzer/1.0 (+python-urllib)"


# --------------------------------------------------------------------------
# 基础设施：配置、日志、HTTP 客户端
# --------------------------------------------------------------------------

class ThreadsError(RuntimeError):
    """Threads Graph API 返回的错误。"""

    def __init__(self, message: str, *, code: Optional[int] = None,
                 subcode: Optional[int] = None, status: Optional[int] = None,
                 payload: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.subcode = subcode
        self.status = status
        self.payload = payload or {}

    def hint(self) -> str:
        """把常见的错误翻译成可执行的排查建议。"""
        code = self.code if self.code is not None else self.status
        if code is None:
            return ("请求没有到达 Threads API（网络层失败）。请检查本机出网、"
                    "代理/防火墙，或稍后重试；公司网络下常见的是 graph.threads.net 被拦截。")
        table = {
            190: "访问令牌无效或已过期。请重新执行 auth，或用 refresh 刷新 long-lived token。",
            10: "缺少权限。请确认测试者已授权 threads_basic / threads_manage_insights，"
                "并在 App Dashboard > App roles 中接受了 Threads Tester 邀请。",
            200: "权限不足。请检查该权限是否已在授权窗口中被授予。",
            4: "触发了接口调用频率限制。稍后重试，或调大 --delay 参数。",
            17: "触发了接口调用频率限制。稍后重试，或调大 --delay 参数。",
            100: "参数或字段不合法（可能引用了当前令牌无权访问的对象）。",
            803: "对象不存在或当前令牌无权访问该对象。",
        }
        return table.get(code, "请参考官方文档的 Troubleshooting 章节。")


def log(msg: str, *, quiet: bool = False) -> None:
    if not quiet:
        print(msg, file=sys.stderr, flush=True)


class HttpClient:
    """带重试与退避的极简 HTTP 客户端（仅标准库）。"""

    def __init__(self, timeout: int = 30, retries: int = 4, delay: float = 0.3,
                 quiet: bool = False):
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self.quiet = quiet
        self.calls = 0

    def _open(self, req: urllib.request.Request) -> Tuple[int, bytes]:
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.status, resp.read()

    def request(self, method: str, url: str,
                params: Optional[Dict[str, Any]] = None,
                data: Optional[Dict[str, Any]] = None) -> dict:
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            url = f"{url}?{urllib.parse.urlencode(clean)}"
        body = urllib.parse.urlencode(data).encode() if data else None

        last_err: Optional[Exception] = None
        for attempt in range(self.retries):
            req = urllib.request.Request(url, data=body, method=method)
            req.add_header("User-Agent", USER_AGENT)
            if body:
                req.add_header("Content-Type", "application/x-www-form-urlencoded")
            http_status: Optional[int] = None
            payload: Any = None
            try:
                self.calls += 1
                http_status, raw = self._open(req)
                payload = json.loads(raw.decode("utf-8", "replace") or "{}")
            except urllib.error.HTTPError as exc:
                http_status = exc.code
                raw = exc.read()
                try:
                    payload = json.loads(raw.decode("utf-8", "replace") or "{}")
                except ValueError:
                    payload = {"raw": raw.decode("utf-8", "replace")}
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                wait = 2 ** attempt
                log(f"    · 网络异常（{exc}），{wait}s 后重试 "
                    f"[{attempt + 1}/{self.retries}]", quiet=self.quiet)
                time.sleep(wait)
                continue

            if isinstance(payload, dict) and "error" in payload:
                err = payload["error"]
                raise ThreadsError(
                    err.get("message", "unknown error"),
                    code=err.get("code"), subcode=err.get("error_subcode"),
                    status=http_status, payload=payload,
                )
            if http_status and http_status >= 500:
                wait = 2 ** attempt
                log(f"    · 服务端 {http_status}，{wait}s 后重试 "
                    f"[{attempt + 1}/{self.retries}]", quiet=self.quiet)
                time.sleep(wait)
                continue
            if not isinstance(payload, dict):
                raise ThreadsError(f"返回值不是 JSON 对象：{payload!r}",
                                   status=http_status, payload={"raw": payload})
            if self.delay:
                time.sleep(self.delay)
            return payload

        raise ThreadsError(f"请求重试 {self.retries} 次仍失败：{last_err}", payload={})


class ThreadsAPI:
    """Threads API 的薄封装。"""

    def __init__(self, access_token: str, http: HttpClient):
        self.token = access_token
        self.http = http

    # ---------- OAuth ----------

    @staticmethod
    def authorize_url(client_id: str, redirect_uri: str, scope: str,
                      state: Optional[str] = None) -> str:
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scope,
            "response_type": "code",
        }
        if state:
            params["state"] = state
        return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"

    @classmethod
    def exchange_code(cls, http: HttpClient, client_id: str, client_secret: str,
                      code: str, redirect_uri: str) -> dict:
        """用授权码换取 short-lived token（有效期 1 小时）。"""
        return http.request(
            "POST", f"{GRAPH_HOST_OAUTH}/oauth/access_token", data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )

    @classmethod
    def exchange_long_lived(cls, http: HttpClient, client_secret: str,
                            short_lived_token: str) -> dict:
        """short-lived -> long-lived（60 天）。"""
        return http.request("GET", f"{GRAPH_HOST}/access_token", params={
            "grant_type": "th_exchange_token",
            "client_secret": client_secret,
            "access_token": short_lived_token,
        })

    @classmethod
    def refresh_long_lived(cls, http: HttpClient, long_lived_token: str) -> dict:
        """刷新 long-lived token（需 token 已存在 >= 24 小时且未过期）。"""
        return http.request("GET", f"{GRAPH_HOST}/refresh_access_token", params={
            "grant_type": "th_refresh_token",
            "access_token": long_lived_token,
        })

    # ---------- 数据读取 ----------

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> dict:
        merged = dict(params or {})
        merged["access_token"] = self.token
        return self.http.request("GET", f"{GRAPH_HOST}/{API_VERSION}/{path}", params=merged)

    def me(self, fields: str = PROFILE_FIELDS) -> dict:
        """GET /me —— 应用范围内用户的主页资料。"""
        return self._get("me", {"fields": fields})

    def list_posts(self, user_id: str = "me", fields: str = POST_FIELDS,
                   limit: int = 50, max_posts: int = 500,
                   since: Optional[str] = None, until: Optional[str] = None,
                   on_page=None) -> List[dict]:
        """GET /{threads-user-id}/threads —— 游标分页拉取用户全部帖子。"""
        posts: List[dict] = []
        page = self._get(f"{user_id}/threads", {
            "fields": fields, "limit": limit, "since": since, "until": until,
        })
        while True:
            data = page.get("data") or []
            posts.extend(data)
            if on_page:
                on_page(len(posts))
            if len(posts) >= max_posts or not data:
                break

            nxt = ((page.get("paging") or {}).get("next"))
            if not nxt:
                after = ((page.get("paging") or {}).get("cursors") or {}).get("after")
                if not after:
                    break
                page = self._get(f"{user_id}/threads", {
                    "fields": fields, "limit": limit, "since": since,
                    "until": until, "after": after,
                })
            else:
                # paging.next 已经是完整 URL
                page = self.http.request("GET", nxt)

        return posts[:max_posts]

    def media_insights(self, media_id: str, metrics: str = MEDIA_METRICS) -> dict:
        """GET /{threads-media-id}/insights —— 单条帖子的 lifetime 洞察。"""
        return self._get(f"{media_id}/insights", {"metric": metrics})

    def user_insights(self, user_id: str = "me", metrics: str = USER_METRICS_DEFAULT,
                      since: Optional[int] = None, until: Optional[int] = None,
                      breakdown: Optional[str] = None) -> dict:
        """GET /{threads-user-id}/threads_insights —— 账号级洞察。"""
        params: Dict[str, Any] = {"metric": metrics}
        if breakdown:
            params["breakdown"] = breakdown
        if since is not None:
            params["since"] = max(int(since), INSIGHTS_EARLIEST_TS)
        if until is not None:
            params["until"] = int(until)
        return self._get(f"{user_id}/threads_insights", params)


# --------------------------------------------------------------------------
# 令牌缓存
# --------------------------------------------------------------------------

def save_token(path: str, token: str, *, kind: str, expires_in: Optional[int],
               user_id: Optional[str]) -> None:
    data = {
        "access_token": token,
        "token_kind": kind,
        "user_id": user_id,
        "obtained_at": datetime.now(timezone.utc).isoformat(),
        "expires_in": expires_in,
        "expires_at": (
            (datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))).isoformat()
            if expires_in else None
        ),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    try:  # 尽力收紧权限，Windows 上该调用意义有限但无害
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_token(path: str) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def resolve_token(args) -> str:
    token = (args.access_token
             or os.environ.get("THREADS_ACCESS_TOKEN")
             or (load_token(args.token_file) or {}).get("access_token"))
    if not token:
        raise SystemExit(
            "未找到访问令牌。三种提供方式任选其一：\n"
            "  1) python threads_tester_analyzer.py auth ...   # 走授权流程生成\n"
            "  2) 设置环境变量 THREADS_ACCESS_TOKEN\n"
            "  3) 命令行传入 --access-token <TOKEN>"
        )
    return token


# --------------------------------------------------------------------------
# 时间与文本工具
# --------------------------------------------------------------------------

TS_FORMATS = ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z",
              "%Y-%m-%dT%H:%M:%S+0000", "%Y-%m-%d")


def parse_ts(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    text = str(value).strip().replace("Z", "+0000")
    for fmt in TS_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def to_local(dt: Optional[datetime], offset_hours: float) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.astimezone(timezone(timedelta(hours=offset_hours)))


URL_RE = re.compile(r"https?://\S+")
HASHTAG_RE = re.compile(r"[#＃]([\w\u4e00-\u9fff]+)")
MENTION_RE = re.compile(r"@([A-Za-z0-9._]+)")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z']{2,}")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

STOPWORDS = {
    "the", "and", "for", "you", "your", "with", "that", "this", "have", "from",
    "are", "was", "were", "but", "not", "all", "can", "will", "just", "into",
    "out", "about", "they", "their", "them", "our", "its", "has", "had", "how",
    "what", "when", "who", "why", "get", "got", "now", "new", "one", "two",
    "https", "http", "www", "com", "here", "more", "than", "then", "been",
}

# 中文虚词/功能字：整词都由这些字组成的候选会被丢弃，减少分词噪声
CJK_STOP_CHARS = set(
    "的了着过是在和与及或也都还很最得而之其有个这那对从为以到说给被把就才只又再"
    "啊吧吗呢呀哦嗯一没不要会能可要你我他她它们上下中前后里外"
)


def _cjk_repeat_terms(text: str, min_count: int = 2,
                      max_len: int = 8) -> Counter:
    """无第三方分词库时的中文关键词提取：
    统计 2~8 字的重复子串，再用"长子串优先"把碎片合并成完整词。"""
    counts: Counter = Counter()
    for run in CJK_RUN_RE.findall(text):
        for n in range(2, min(max_len, len(run)) + 1):
            for i in range(len(run) - n + 1):
                counts[run[i:i + n]] += 1

    candidates = {t: c for t, c in counts.items()
                  if c >= min_count and not all(ch in CJK_STOP_CHARS for ch in t)}
    selected: Dict[str, int] = {}
    for term in sorted(candidates, key=lambda t: (-len(t), -candidates[t])):
        if any(term in longer and candidates[longer] >= candidates[term]
               for longer in selected):
            continue
        selected[term] = candidates[term]
    return Counter(selected)


def _terms_with_jieba(text: str) -> Optional[Counter]:
    """安装了 jieba 就用它做中文分词，效果更好；没装则返回 None。"""
    try:
        import jieba  # type: ignore
    except ImportError:
        return None
    counter: Counter = Counter()
    for word in jieba.cut(text):
        word = word.strip()
        if (len(word) >= 2 and CJK_RUN_RE.fullmatch(word)
                and not all(ch in CJK_STOP_CHARS for ch in word)):
            counter[word] += 1
    return counter


def extract_terms(text: str, top_n: int = 30) -> List[Tuple[str, int]]:
    """轻量关键词提取：英文按词，中文优先 jieba，缺失时退化为重复子串统计。"""
    counter: Counter = Counter()
    for word in LATIN_WORD_RE.findall(text):
        low = word.lower()
        if low not in STOPWORDS:
            counter[low] += 1

    cjk = _terms_with_jieba(text)
    if cjk is None:
        counter.update(_cjk_repeat_terms(text))
    else:
        counter.update(cjk)
    return counter.most_common(top_n)


# --------------------------------------------------------------------------
# 洞察数值抽取（兼容 values / total_value / link_total_values / breakdowns）
# --------------------------------------------------------------------------

def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", ""))
        except ValueError:
            return None
    return None


def flatten_insight_item(item: dict) -> Dict[str, Any]:
    """把单条 insight 记录压平成 {name: {...}} 结构。"""
    name = item.get("name") or "unknown"
    out: Dict[str, Any] = {"name": name, "period": item.get("period"),
                           "title": item.get("title")}

    total = _num((item.get("total_value") or {}).get("value")
                 if isinstance(item.get("total_value"), dict) else item.get("total_value"))
    if total is not None:
        out["total"] = total

    series = item.get("values")
    if isinstance(series, list):
        points = []
        for point in series:
            if not isinstance(point, dict):
                continue
            val = _num(point.get("value"))
            if val is None:
                continue
            points.append({"value": val, "end_time": point.get("end_time")})
        if points:
            out["series"] = points
            out["total"] = float(sum(p["value"] for p in points))

    links = item.get("link_total_values")
    if isinstance(links, list):
        pairs = []
        for link in links:
            if not isinstance(link, dict):
                continue
            val = _num(link.get("value"))
            if val is None:
                continue
            pairs.append({"value": val, "link_url": link.get("link_url")})
        if pairs:
            out["by_link"] = pairs
            out["total"] = float(sum(p["value"] for p in pairs))

    tv = item.get("total_value")
    if isinstance(tv, dict) and isinstance(tv.get("breakdowns"), list):
        groups: Dict[str, List[dict]] = defaultdict(list)
        for breakdown in tv["breakdowns"]:
            keys = breakdown.get("dimension_keys") or []
            key = keys[0] if keys else "unknown"
            for row in breakdown.get("results") or []:
                val = _num(row.get("value"))
                if val is None:
                    continue
                values = row.get("dimension_values") or []
                groups[key].append({
                    "label": values[0] if values else "unknown",
                    "value": val,
                })
        out["breakdowns"] = dict(groups)

    return out


def flatten_insights(payload: Optional[dict]) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    for item in (payload or {}).get("data") or []:
        if isinstance(item, dict):
            flat = flatten_insight_item(item)
            result[flat["name"]] = flat
    return result


def metric_total(flat: Dict[str, Dict[str, Any]], name: str,
                 default: int = 0) -> int:
    value = (flat.get(name) or {}).get("total")
    return int(value) if value is not None else default


# --------------------------------------------------------------------------
# 分析
# --------------------------------------------------------------------------

MEDIA_TYPE_LABELS = {
    "TEXT_POST": "纯文本 / 投票 / GIF",
    "IMAGE": "图片",
    "VIDEO": "视频",
    "CAROUSEL_ALBUM": "多图轮播",
    "AUDIO": "音频",
    "REPOST_FACADE": "转发（他人内容）",
}


@dataclass
class PostRecord:
    """一条帖子的原始字段 + 洞察 + 派生指标。"""

    id: str
    media_type: str = ""
    permalink: str = ""
    text: str = ""
    topic_tag: str = ""
    shortcode: str = ""
    timestamp: Optional[datetime] = None
    is_quote_post: bool = False
    has_media: bool = False
    has_link: bool = False
    hashtags: List[str] = field(default_factory=list)
    mentions: List[str] = field(default_factory=list)
    metrics: Dict[str, int] = field(default_factory=dict)
    insights_error: Optional[str] = None

    @property
    def interactions(self) -> int:
        """互动总量：点赞 + 回复 + 转发 + 引用。"""
        return sum(self.metrics.get(k, 0)
                   for k in ("likes", "replies", "reposts", "quotes"))

    @property
    def views(self) -> int:
        return self.metrics.get("views", 0)

    @property
    def engagement_rate(self) -> Optional[float]:
        """互动率 = 互动 / 播放量。无播放量时返回 None。"""
        return (self.interactions / self.views) if self.views else None


def build_post_records(posts: Sequence[dict],
                       insights_by_id: Dict[str, Dict[str, Dict[str, Any]]]) -> List[PostRecord]:
    records: List[PostRecord] = []
    for raw in posts:
        text = raw.get("text") or ""
        raw_id = str(raw.get("id"))
        insights = insights_by_id.get(raw_id)
        failed = insights is None and raw_id in insights_by_id
        insights = insights or {}
        record = PostRecord(
            id=raw_id,
            media_type=raw.get("media_type") or "",
            permalink=raw.get("permalink") or "",
            text=text,
            topic_tag=raw.get("topic_tag") or "",
            shortcode=raw.get("shortcode") or "",
            timestamp=parse_ts(raw.get("timestamp")),
            is_quote_post=bool(raw.get("is_quote_post")),
            has_media=bool(raw.get("media_url") or raw.get("thumbnail_url")
                           or raw.get("children")),
            has_link=bool(raw.get("link_attachment_url") or URL_RE.search(text)),
            hashtags=HASHTAG_RE.findall(text),
            mentions=MENTION_RE.findall(text),
            metrics={
                name: int(insights.get(name, {}).get("total") or 0)
                for name in ("views", "likes", "replies", "reposts", "quotes", "shares")
            },
            insights_error="接口调用失败，未取得洞察数据" if failed else None,
        )
        records.append(record)
    records.sort(key=lambda r: r.timestamp or datetime.min.replace(tzinfo=timezone.utc),
                 reverse=True)
    return records


def period_stats(records: Sequence[PostRecord]) -> Dict[str, Any]:
    def total(key: str) -> int:
        return sum(r.metrics.get(key, 0) for r in records)
    if not records:
        return {"posts": 0, "views": None, "likes": None, "replies": None,
                "reposts": None, "quotes": None, "shares": None,
                "interactions": None, "avg_interactions": None, "avg_views": None,
                "engagement_rate": None}
    views = total("views")
    interactions = sum(r.interactions for r in records)
    return {
        "posts": len(records),
        "views": views,
        "likes": total("likes"),
        "replies": total("replies"),
        "reposts": total("reposts"),
        "quotes": total("quotes"),
        "shares": total("shares"),
        "interactions": interactions,
        "avg_interactions": interactions / len(records),
        "avg_views": views / len(records),
        "engagement_rate": (interactions / views) if views else None,
    }


def analyze(profile: dict, posts: Sequence[dict],
            insights_by_id: Dict[str, Dict[str, Dict[str, Any]]],
            user_insights: Optional[dict], demographics: Optional[dict],
            *, tz_offset: float, top_n: int, window_days: int) -> Dict[str, Any]:
    records = build_post_records(posts, insights_by_id)
    with_insights = [r for r in records if r.insights_error is None]
    timed = [r for r in records if r.timestamp]

    result: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tz_offset_hours": tz_offset,
        "profile": {
            "id": profile.get("id"),
            "username": profile.get("username"),
            "name": profile.get("name"),
            "biography_length": len(profile.get("threads_biography") or ""),
            "is_verified": profile.get("is_verified"),
            "profile_picture_url": profile.get("threads_profile_picture_url"),
        },
        "coverage": {
            "posts_fetched": len(records),
            "posts_with_insights": len(with_insights),
            "posts_without_insights": len(records) - len(with_insights),
            "date_first": min((r.timestamp for r in timed), default=None),
            "date_last": max((r.timestamp for r in timed), default=None),
            "window_days": window_days,
        },
    }

    # --- 账号级洞察 ---
    user_flat = flatten_insights(user_insights)
    followers = metric_total(user_flat, "followers_count") or None
    user_summary = {
        "followers_count": followers,
        "views": metric_total(user_flat, "views"),
        "likes": metric_total(user_flat, "likes"),
        "replies": metric_total(user_flat, "replies"),
        "reposts": metric_total(user_flat, "reposts"),
        "quotes": metric_total(user_flat, "quotes"),
        "clicks": metric_total(user_flat, "clicks"),
        "views_series": (user_flat.get("views") or {}).get("series") or [],
        "clicks_by_link": (user_flat.get("clicks") or {}).get("by_link") or [],
    }
    result["account_insights"] = user_summary
    demo = flatten_insights(demographics)
    result["follower_demographics"] = (demo.get("follower_demographics") or {}).get(
        "breakdowns") or {}

    # --- 帖子整体表现 ---
    overall = period_stats(with_insights)
    if followers and overall.get("interactions") is not None:
        overall["interactions_per_follower"] = overall["interactions"] / followers
    result["overall"] = overall

    # --- 最近 N 天 vs 前 N 天 ---
    if timed:
        now = max(r.timestamp for r in timed)
        recent_cut = now - timedelta(days=window_days)
        prev_cut = recent_cut - timedelta(days=window_days)
        recent = [r for r in with_insights
                  if r.timestamp and r.timestamp > recent_cut]
        previous = [r for r in with_insights
                    if r.timestamp and prev_cut < r.timestamp <= recent_cut]
        result["period_comparison"] = {
            "window_days": window_days,
            "recent": period_stats(recent),
            "previous": period_stats(previous),
        }

    # --- 内容构成 ---
    type_counter = Counter(r.media_type or "UNKNOWN" for r in records)
    result["content"] = {
        "media_types": [
            {"type": key, "label": MEDIA_TYPE_LABELS.get(key, key), "count": cnt,
             "share": cnt / len(records) if records else 0}
            for key, cnt in type_counter.most_common()
        ],
        "posts_with_media": sum(1 for r in records if r.has_media),
        "posts_with_link": sum(1 for r in records if r.has_link),
        "posts_with_hashtag": sum(1 for r in records if r.hashtags),
        "quote_posts": sum(1 for r in records if r.is_quote_post),
        "avg_text_length": round(
            statistics.fmean([len(r.text) for r in records]), 1) if records else 0,
        "median_text_length": statistics.median(
            [len(r.text) for r in records]) if records else 0,
        "topic_tags": Counter(r.topic_tag for r in records if r.topic_tag).most_common(10),
        "top_hashtags": Counter(
            tag.lower() for r in records for tag in r.hashtags).most_common(15),
        "top_mentions": Counter(
            m.lower() for r in records for m in r.mentions).most_common(10),
        "top_terms": extract_terms(" ".join(r.text for r in records), top_n=20),
    }

    # --- 发布节奏（转换到本地时区） ---
    if timed:
        local = [to_local(r.timestamp, tz_offset) for r in timed]
        weekday = Counter(d.strftime("%A") for d in local)
        hour = Counter(d.hour for d in local)
        stamps = [r.timestamp for r in timed]
        span = (max(stamps) - min(stamps)).days + 1
        weeks = max(span / 7.0, 1 / 7.0)
        result["cadence"] = {
            "span_days": span,
            "posts_per_week": len(timed) / weeks,
            "posts_per_day": len(timed) / span,
            "by_weekday": [
                {"weekday": day, "count": weekday.get(day, 0)}
                for day in ("Monday", "Tuesday", "Wednesday", "Thursday",
                            "Friday", "Saturday", "Sunday")
            ],
            "by_hour": [{"hour": h, "count": hour.get(h, 0)} for h in range(24)],
            "best_hours": [h for h, _ in hour.most_common(3)],
            "best_weekday": weekday.most_common(1)[0][0] if weekday else None,
            "median_gap_hours": round(statistics.median(
                [(b.timestamp - a.timestamp).total_seconds() / 3600
                 for a, b in zip(sorted(timed, key=lambda r: r.timestamp)[:-1],
                                 sorted(timed, key=lambda r: r.timestamp)[1:])]
            ), 1) if len(timed) > 1 else None,
        }

    # --- 排行 ---
    def top(key, n=top_n):
        ranked = sorted(records, key=lambda r: r.metrics.get(key, 0), reverse=True)
        return [{"id": r.id, "timestamp": r.timestamp, "metric": r.metrics.get(key, 0),
                 "views": r.views, "interactions": r.interactions,
                 "media_type": r.media_type, "permalink": r.permalink,
                 "excerpt": (r.text or "").replace("\n", " ")[:110]}
                for r in ranked[:n]]

    result["top_posts"] = {
        "by_views": top("views"),
        "by_likes": top("likes"),
        "by_replies": top("replies"),
        "by_reposts": top("reposts"),
        "by_interactions": sorted(
            [{"id": r.id, "timestamp": r.timestamp, "metric": r.interactions,
              "views": r.views, "interactions": r.interactions,
              "media_type": r.media_type, "permalink": r.permalink,
              "excerpt": (r.text or "").replace("\n", " ")[:110]}
             for r in records],
            key=lambda x: x["metric"], reverse=True)[:top_n],
        "by_engagement_rate": sorted(
            [{"id": r.id, "timestamp": r.timestamp,
              "metric": round(r.engagement_rate, 4), "interactions": r.interactions,
              "views": r.views, "media_type": r.media_type, "permalink": r.permalink,
              "excerpt": (r.text or "").replace("\n", " ")[:110]}
             for r in with_insights if r.engagement_rate is not None],
            key=lambda x: x["metric"], reverse=True)[:top_n],
    }

    result["_records"] = records
    return result


# --------------------------------------------------------------------------
# 输出：控制台 / Markdown / CSV / JSON
# --------------------------------------------------------------------------

def fmt_int(value: Any) -> str:
    return f"{int(value):,}" if isinstance(value, (int, float)) else "-"


def fmt_pct(value: Optional[float]) -> str:
    return f"{value * 100:.2f}%" if value is not None else "-"


def fmt_dt(value: Optional[datetime], tz_offset: float) -> str:
    local = to_local(value, tz_offset)
    return local.strftime("%Y-%m-%d %H:%M") if local else "-"


def print_console(result: Dict[str, Any], tz_offset: float) -> None:
    profile = result["profile"]
    account = result["account_insights"]
    overall = result["overall"]
    coverage = result["coverage"]

    line = "=" * 62
    print(f"\n{line}\nThreads 测试者数据分析报告\n{line}")
    print(f"账号        : @{profile['username']}（{profile['name'] or '-'}）")
    print(f"用户 ID     : {profile['id']}")
    print(f"认证状态    : {'已认证' if profile['is_verified'] else '未认证'}")
    if account.get("followers_count"):
        print(f"粉丝数      : {fmt_int(account['followers_count'])}")

    since = fmt_dt(coverage["date_first"], tz_offset)
    until = fmt_dt(coverage["date_last"], tz_offset)
    print(f"帖子范围    : {since} ~ {until}（共 {coverage['posts_fetched']} 条）")
    missing = coverage.get("posts_without_insights") or 0
    if missing:
        print(f"数据覆盖    : {coverage['posts_with_insights']} 条有洞察数据，"
              f"{missing} 条没有（聚合指标已排除后者）")

    print(f"\n{'-' * 62}\n帖子表现（全部已获取帖子）\n{'-' * 62}")
    print(f"播放/展示 {fmt_int(overall.get('views'))}   点赞 {fmt_int(overall.get('likes'))}   "
          f"回复 {fmt_int(overall.get('replies'))}   转发 {fmt_int(overall.get('reposts'))}   "
          f"引用 {fmt_int(overall.get('quotes'))}")
    print(f"单帖均值    : 播放 {fmt_int(overall.get('avg_views'))}   "
          f"互动 {fmt_int(overall.get('avg_interactions'))}")
    print(f"互动率      : {fmt_pct(overall.get('engagement_rate'))}（互动 / 播放）")

    comparison = result.get("period_comparison")
    if comparison:
        days = comparison["window_days"]
        recent, previous = comparison["recent"], comparison["previous"]
        print(f"\n{'-' * 62}\n最近 {days} 天 vs 前 {days} 天\n{'-' * 62}")
        print(f"发帖数      : {recent.get('posts', 0)} ← {previous.get('posts', 0)}")
        print(f"播放量      : {fmt_int(recent.get('views'))} ← {fmt_int(previous.get('views'))}")
        print(f"互动量      : {fmt_int(recent.get('interactions'))} ← "
              f"{fmt_int(previous.get('interactions'))}")
        print(f"平均互动率  : {fmt_pct(recent.get('engagement_rate'))} ← "
              f"{fmt_pct(previous.get('engagement_rate'))}")

    content = result["content"]
    print(f"\n{'-' * 62}\n内容构成\n{'-' * 62}")
    for item in content["media_types"]:
        print(f"  {item['label']:<16} {item['count']:>4} 条  {item['share'] * 100:5.1f}%")
    print(f"  含媒体 {content['posts_with_media']} 条 / 含链接 {content['posts_with_link']} 条"
          f" / 含话题标签 {content['posts_with_hashtag']} 条")
    print(f"  平均文本长度 {content['avg_text_length']} 字符（中位数 "
          f"{content['median_text_length']}）")
    if content["top_hashtags"]:
        print("  高频标签    : " + "、".join(f"#{t}({c})"
                                        for t, c in content["top_hashtags"][:8]))
    if content["topic_tags"]:
        print("  话题标签    : " + "、".join(f"{t}({c})"
                                        for t, c in content["topic_tags"][:5]))
    if content["top_terms"]:
        print("  高频词      : " + "、".join(f"{t}({c})"
                                        for t, c in content["top_terms"][:10]))

    cadence = result.get("cadence")
    if cadence:
        print(f"\n{'-' * 62}\n发布节奏（UTC{tz_offset:+g}）\n{'-' * 62}")
        print(f"频率        : 每周 {cadence['posts_per_week']:.2f} 条"
              f"（跨度 {cadence['span_days']} 天）")
        print(f"最活跃星期  : {cadence['best_weekday']}")
        print(f"最活跃时段  : " + "、".join(f"{h:02d}:00" for h in cadence["best_hours"]))
        if cadence.get("median_gap_hours") is not None:
            print(f"发帖间隔    : 中位数 {cadence['median_gap_hours']} 小时")

    print(f"\n{'-' * 62}\n表现最好的帖子\n{'-' * 62}")
    for rank, item in enumerate(result["top_posts"]["by_interactions"][:5], 1):
        print(f"{rank}. [{fmt_dt(item['timestamp'], tz_offset)}] "
              f"互动 {item['metric']} / 播放 {item['views']}")
        print(f"   {item['excerpt'] or '(无正文)'}")
        if item.get("permalink"):
            print(f"   {item['permalink']}")
    print()


def render_markdown(result: Dict[str, Any]) -> str:
    tz = result["tz_offset_hours"]
    profile = result["profile"]
    account = result["account_insights"]
    overall = result["overall"]
    coverage = result["coverage"]
    content = result["content"]

    out: List[str] = []
    add = out.append
    add("# Threads 测试者数据分析报告")
    add("")
    add(f"- 生成时间（UTC）：{result['generated_at']}")
    add(f"- 账号：@{profile['username']}（{profile['name'] or '-'}）")
    add(f"- 用户 ID：`{profile['id']}`")
    add(f"- 认证状态：{'已认证' if profile['is_verified'] else '未认证'}")
    add(f"- 帖子数量：{coverage['posts_fetched']} 条，"
        f"时间范围 {fmt_dt(coverage['date_first'], tz)} ~ {fmt_dt(coverage['date_last'], tz)}")
    add(f"- 时区换算：UTC{tz:+g}")
    if coverage.get("posts_without_insights"):
        add(f"- 数据覆盖：{coverage['posts_with_insights']} 条帖子有洞察数据，"
            f"{coverage['posts_without_insights']} 条缺失（聚合指标已排除缺失项）")
    add("")

    add("## 1. 账号概览")
    add("")
    add("| 指标 | 数值 |")
    add("| --- | --- |")
    add(f"| 粉丝数 | {fmt_int(account.get('followers_count'))} |")
    add(f"| 播放 / 展示 | {fmt_int(overall.get('views'))} |")
    add(f"| 点赞 | {fmt_int(overall.get('likes'))} |")
    add(f"| 回复 | {fmt_int(overall.get('replies'))} |")
    add(f"| 转发 | {fmt_int(overall.get('reposts'))} |")
    add(f"| 引用 | {fmt_int(overall.get('quotes'))} |")
    add(f"| 分享 | {fmt_int(overall.get('shares'))} |")
    add(f"| 互动总量（赞+回复+转+引） | {fmt_int(overall.get('interactions'))} |")
    add(f"| 单帖平均互动 | {fmt_int(overall.get('avg_interactions'))} |")
    add(f"| 单帖平均播放 | {fmt_int(overall.get('avg_views'))} |")
    add(f"| 互动率（互动 / 播放） | {fmt_pct(overall.get('engagement_rate'))} |")
    if overall.get("interactions_per_follower"):
        add(f"| 互动 / 粉丝 | {fmt_pct(overall['interactions_per_follower'])} |")
    add("")

    comparison = result.get("period_comparison")
    if comparison:
        days = comparison["window_days"]
        recent, previous = comparison["recent"], comparison["previous"]
        add(f"## 2. 最近 {days} 天 vs 前 {days} 天")
        add("")
        add(f"| 指标 | 最近 {days} 天 | 前 {days} 天 |")
        add("| --- | --- | --- |")
        add(f"| 发帖数 | {recent.get('posts', 0)} | {previous.get('posts', 0)} |")
        add(f"| 播放量 | {fmt_int(recent.get('views'))} | {fmt_int(previous.get('views'))} |")
        add(f"| 互动量 | {fmt_int(recent.get('interactions'))} | "
            f"{fmt_int(previous.get('interactions'))} |")
        add(f"| 单帖平均互动 | {fmt_int(recent.get('avg_interactions'))} | "
            f"{fmt_int(previous.get('avg_interactions'))} |")
        add(f"| 互动率 | {fmt_pct(recent.get('engagement_rate'))} | "
            f"{fmt_pct(previous.get('engagement_rate'))} |")
        add("")

    add("## 3. 内容构成")
    add("")
    add("| 类型 | 数量 | 占比 |")
    add("| --- | --- | --- |")
    for item in content["media_types"]:
        add(f"| {item['label']} | {item['count']} | {item['share'] * 100:.1f}% |")
    add("")
    add(f"- 含媒体：{content['posts_with_media']} 条；含链接：{content['posts_with_link']} 条；"
        f"含话题标签：{content['posts_with_hashtag']} 条；引用帖：{content['quote_posts']} 条")
    add(f"- 文本长度：平均 {content['avg_text_length']} 字符，"
        f"中位数 {content['median_text_length']} 字符")
    if content["top_hashtags"]:
        add("- 高频标签：" + "、".join(f"`#{t}`({c})" for t, c in content["top_hashtags"]))
    if content["top_mentions"]:
        add("- 高频 @：" + "、".join(f"`@{t}`({c})" for t, c in content["top_mentions"]))
    if content["topic_tags"]:
        add("- 话题标签：" + "、".join(f"{t}({c})" for t, c in content["topic_tags"]))
    if content["top_terms"]:
        add("- 高频词：" + "、".join(f"{t}({c})" for t, c in content["top_terms"]))
    add("")

    cadence = result.get("cadence")
    if cadence:
        add("## 4. 发布节奏")
        add("")
        add(f"- 覆盖 {cadence['span_days']} 天，平均每周 "
            f"{cadence['posts_per_week']:.2f} 条（每天 {cadence['posts_per_day']:.2f} 条）")
        add(f"- 最活跃星期：{cadence['best_weekday']}")
        add(f"- 最活跃时段（UTC{tz:+g}）：" +
            "、".join(f"{h:02d}:00" for h in cadence["best_hours"]))
        if cadence.get("median_gap_hours") is not None:
            add(f"- 发帖间隔中位数：{cadence['median_gap_hours']} 小时")
        add("")
        add("| 星期 | 发帖数 |")
        add("| --- | --- |")
        for row in cadence["by_weekday"]:
            add(f"| {row['weekday']} | {row['count']} |")
        add("")

    add("## 5. 表现最好的帖子")
    add("")
    for label, key in (("互动总量", "by_interactions"), ("播放量", "by_views"),
                       ("点赞", "by_likes"), ("回复", "by_replies"),
                       ("互动率", "by_engagement_rate")):
        rows = result["top_posts"].get(key) or []
        if not rows:
            continue
        add(f"### 按{label} Top {len(rows)}")
        add("")
        add("| # | 时间 | 数值 | 播放 | 链接 | 摘要 |")
        add("| --- | --- | --- | --- | --- | --- |")
        for idx, row in enumerate(rows, 1):
            value = (fmt_pct(row["metric"]) if key == "by_engagement_rate"
                     else fmt_int(row["metric"]))
            views = fmt_int(row.get("views")) if row.get("views") is not None else "-"
            link = row.get("permalink") or "-"
            excerpt = (row.get("excerpt") or "").replace("|", "\\|")[:90]
            add(f"| {idx} | {fmt_dt(row.get('timestamp'), tz)} | {value} | {views} "
                f"| {link} | {excerpt} |")
        add("")

    demographics = result.get("follower_demographics") or {}
    if demographics:
        add("## 6. 粉丝画像")
        add("")
        for dimension, rows in demographics.items():
            top = sorted(rows, key=lambda r: r["value"], reverse=True)[:10]
            total = sum(r["value"] for r in rows) or 1
            add(f"### 按 {dimension}")
            add("")
            add("| 取值 | 人数 | 占比 |")
            add("| --- | --- | --- |")
            for row in top:
                add(f"| {row['label']} | {fmt_int(row['value'])} "
                    f"| {row['value'] / total * 100:.1f}% |")
            add("")

    views_series = account.get("views_series") or []
    if views_series:
        add("## 7. 主页浏览量时间序列（账号级 insights）")
        add("")
        add("| 日期 | 浏览量 |")
        add("| --- | --- |")
        for point in views_series:
            add(f"| {fmt_dt(parse_ts(point.get('end_time')), tz)} "
                f"| {fmt_int(point.get('value'))} |")
        add("")

    add("## 8. 数据说明")
    add("")
    add("- 数据来源：Threads Graph API `graph.threads.net/v1.0`，"
        "作用域为已授权该应用的 Threads 测试者账号。")
    add("- 帖子级指标（`views/likes/replies/reposts/quotes/shares`）为 lifetime 口径，"
        "不包含嵌套回复的数据；转发他人内容的帖子（`REPOST_FACADE`）返回空值。")
    add(f"- 账号级指标为最近 {coverage['window_days']} 天口径；"
        "`since/until` 早于 2024-04-13 会被接口拒绝。")
    add("- 粉丝画像需账号粉丝数 ≥ 100，且只支持单一 `breakdown` 维度。")
    add("")
    return "\n".join(out)


def write_csv(path: str, records: Sequence[PostRecord],
              tz_offset: float) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "id", "published_at_local", "media_type", "topic_tag",
            "text_length", "hashtags", "mentions", "has_media", "has_link",
            "is_quote_post", "views", "likes", "replies", "reposts", "quotes",
            "shares", "interactions", "engagement_rate", "permalink", "text",
        ])
        for r in records:
            writer.writerow([
                r.id, fmt_dt(r.timestamp, tz_offset), r.media_type, r.topic_tag,
                len(r.text), " ".join(f"#{t}" for t in r.hashtags),
                " ".join(f"@{m}" for m in r.mentions),
                int(r.has_media), int(r.has_link), int(r.is_quote_post),
                r.metrics.get("views", 0), r.metrics.get("likes", 0),
                r.metrics.get("replies", 0), r.metrics.get("reposts", 0),
                r.metrics.get("quotes", 0), r.metrics.get("shares", 0),
                r.interactions,
                f"{r.engagement_rate:.4f}" if r.engagement_rate is not None else "",
                r.permalink, r.text,
            ])


def write_json(path: str, obj: Any) -> None:
    def default(value):
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, PostRecord):
            data = dict(value.__dict__)
            data["timestamp"] = value.timestamp.isoformat() if value.timestamp else None
            data["interactions"] = value.interactions
            data["engagement_rate"] = value.engagement_rate
            return data
        return str(value)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, default=default)


def strip_private(result: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in result.items() if not k.startswith("_")}


# --------------------------------------------------------------------------
# 子命令实现
# --------------------------------------------------------------------------

class _CallbackHandler(BaseHTTPRequestHandler):
    captured: Dict[str, str] = {}

    def do_GET(self):  # noqa: N802 - http.server 接口
        query = urllib.parse.urlparse(self.path).query
        params = dict(urllib.parse.parse_qsl(query))
        if "code" in params or "error" in params:
            _CallbackHandler.captured = params
            body = ("<html><meta charset='utf-8'><body style='font-family:sans-serif'>"
                    "<h2>授权已返回，可以关闭此页面。</h2>"
                    "<p>请回到运行脚本的终端查看结果。</p></body></html>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_args):  # 静音默认访问日志
        return


def ensure_self_signed_cert(cert_path: str, key_path: str,
                            host: str = "localhost") -> Tuple[str, str]:
    """本地 https 调试用的自签证书，已存在则直接复用。"""
    if os.path.exists(cert_path) and os.path.exists(key_path):
        return cert_path, key_path
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        raise SystemExit(
            "生成自签证书需要 cryptography：pip install cryptography\n"
            "或改为 --manual 手动模式，或提供已有的 --tls-cert/--tls-key。"
        )

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName(host),
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    with open(key_path, "wb") as fh:
        fh.write(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
    with open(cert_path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    log(f"    已生成自签证书：{cert_path} / {key_path}"
        "（浏览器会提示「连接不安全」，选择继续访问即可）")
    return cert_path, key_path


def wait_for_code(redirect_uri: str, *, listen: Optional[str] = None,
                  timeout: int = 300, tls_cert: Optional[str] = None,
                  tls_key: Optional[str] = None) -> Dict[str, str]:
    """在本地起一个临时服务，等待授权回调。

    redirect_uri 是登记在 App Dashboard 里的那个地址（通常必须是 https），
    listen 则是本地真正监听的 host:port —— 用隧道时两者并不相同。
    """
    parsed = urllib.parse.urlparse(redirect_uri)
    if listen:
        host, _, port_text = listen.partition(":")
        host = host or "127.0.0.1"
        port = int(port_text) if port_text else (443 if tls_cert else 80)
    else:
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if not tls_cert and (tls_key or (parsed.scheme == "https" and not listen)):
        raise SystemExit(
            "redirect_uri 是 https，但本地没有提供证书。三种选择：\n"
            "  1) 自签证书后加 --tls-cert/--tls-key（见 README 的本地调试章节）\n"
            "  2) 用隧道把公网 https 地址转发到本地，再配 --listen 127.0.0.1:<端口>\n"
            "  3) 用 --manual 手动模式，从浏览器地址栏复制 code"
        )

    server = HTTPServer((host, port), _CallbackHandler)
    if tls_cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(tls_cert, tls_key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    scheme = "https" if tls_cert else "http"
    log(f"    本地回调服务已启动：{scheme}://{host}:{port}{parsed.path or '/'}"
        f"（等待 {timeout}s；请确保 {redirect_uri} 的流量能到达这里）")
    try:
        deadline = time.time() + timeout
        while time.time() < deadline and not _CallbackHandler.captured:
            time.sleep(0.3)
    finally:
        server.shutdown()
        server.server_close()
    return _CallbackHandler.captured


def cmd_auth(args) -> int:
    client_id = args.client_id or os.environ.get("THREADS_APP_ID")
    client_secret = args.client_secret or os.environ.get("THREADS_APP_SECRET")
    redirect_uri = args.redirect_uri or os.environ.get("THREADS_REDIRECT_URI")
    if not (client_id and client_secret and redirect_uri):
        raise SystemExit(
            "auth 需要三个参数：--client-id（Threads App ID）、"
            "--client-secret（Threads App Secret）、--redirect-uri（已登记的回调地址）。\n"
            "也可以写成环境变量 THREADS_APP_ID / THREADS_APP_SECRET / THREADS_REDIRECT_URI，"
            "或放进 .env 文件。"
        )

    url = ThreadsAPI.authorize_url(client_id, redirect_uri, args.scope,
                                   state=args.state or "threads-tester")
    print(f"\n回调地址：{redirect_uri}")
    print("（该值必须与 App Dashboard > Settings > Client OAuth Settings 里的"
          "「valid OAuth redirect URIs」完全一致，注意结尾的斜杠）")
    print("\n请在浏览器中打开下面的授权链接，并用【Threads 测试者】账号登录并同意授权：\n")
    print(url)
    print()
    if args.print_url_only:
        return 0

    code = args.code
    if not code and not args.manual:
        tls_cert, tls_key = args.tls_cert, args.tls_key
        if args.tls_self_signed and not tls_cert:
            tls_cert, tls_key = ensure_self_signed_cert(
                tls_cert or ".threads_localhost_cert.pem",
                tls_key or ".threads_localhost_key.pem",
            )
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        try:
            captured = wait_for_code(redirect_uri, listen=args.listen,
                                     timeout=args.timeout, tls_cert=tls_cert,
                                     tls_key=tls_key)
        except SystemExit as exc:
            log(f"    无法自动接收回调：\n{exc}\n    改为手动模式继续。")
            captured = {}
        except Exception as exc:  # 端口占用等
            log(f"    本地回调失败（{exc}），切换为手动模式。")
            captured = {}
        if captured.get("error"):
            raise SystemExit(f"授权被拒绝：{captured.get('error_description', captured['error'])}")
        code = captured.get("code")

    if not code:
        raw = input("请粘贴浏览器跳转后的完整地址（或其中的 code 参数）：\n> ").strip()
        if "code=" in raw:
            raw = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(raw).query)).get("code", raw)
        code = raw.rstrip("#_").strip()

    if not code:
        raise SystemExit("没有拿到授权码，流程中止。")

    http = HttpClient(timeout=args.timeout_http, quiet=args.quiet)
    log("    正在用授权码换取 short-lived token ...")
    short = ThreadsAPI.exchange_code(http, client_id, client_secret, code, redirect_uri)
    token = short.get("access_token")
    if not token:
        raise SystemExit(f"换取 short-lived token 失败：{short}")

    user_id = short.get("user_id")
    expires_in = 3600
    if not args.no_long_lived:
        try:
            log("    正在换取 long-lived token（60 天）...")
            long_lived = ThreadsAPI.exchange_long_lived(http, client_secret, token)
            if long_lived.get("access_token"):
                token = long_lived["access_token"]
                expires_in = int(long_lived.get("expires_in") or 5183944)
        except ThreadsError as exc:
            log(f"    换取 long-lived token 失败（{exc}），保留 short-lived token。")

    save_token(args.token_file, token, kind="long_lived" if expires_in > 3600 else "short_lived",
               expires_in=expires_in, user_id=str(user_id) if user_id else None)
    print(f"\n令牌已保存到 {args.token_file}"
          f"（{'长期有效' if expires_in > 3600 else '1 小时有效'}）。")
    print("下一步：python threads_tester_analyzer.py analyze\n")
    return 0


def cmd_refresh(args) -> int:
    token = resolve_token(args)
    http = HttpClient(timeout=args.timeout_http, quiet=args.quiet)
    log("    正在刷新 long-lived token ...")
    data = ThreadsAPI.refresh_long_lived(http, token)
    new_token = data.get("access_token")
    if not new_token:
        raise SystemExit(f"刷新失败：{data}")
    cached = load_token(args.token_file) or {}
    save_token(args.token_file, new_token, kind="long_lived",
               expires_in=int(data.get("expires_in") or 5183944),
               user_id=cached.get("user_id"))
    print(f"刷新成功，新令牌已写入 {args.token_file}，"
          f"剩余有效期约 {int(data.get('expires_in', 0)) / 86400:.1f} 天。")
    return 0


def collect(api: ThreadsAPI, args) -> Tuple[dict, List[dict], Dict[str, Any], dict, dict]:
    """按文档顺序抓取四类数据。"""
    log("  · 读取测试者主页资料 GET /me ...")
    profile = api.me()
    log(f"    账号：@{profile.get('username')}（id={profile.get('id')}）")

    log("  · 读取帖子列表 GET /me/threads ...")
    posts = api.list_posts(
        max_posts=args.max_posts, limit=args.page_size,
        since=args.since, until=args.until,
        on_page=lambda n: log(f"    已获取 {n} 条帖子 ..."),
    )
    log(f"    共 {len(posts)} 条帖子")

    insights_by_id: Dict[str, Any] = {str(p.get("id")): None for p in posts}
    if not args.no_insights:
        log(f"  · 读取每条帖子的洞察 GET /{{media-id}}/insights（{len(posts)} 次调用）...")
        failed = 0
        for idx, post in enumerate(posts, 1):
            media_id = str(post.get("id"))
            try:
                payload = api.media_insights(media_id, args.media_metrics)
                insights_by_id[media_id] = flatten_insights(payload)
            except ThreadsError as exc:
                insights_by_id[media_id] = None
                failed += 1
                log(f"    ! 帖子 {media_id} 洞察读取失败：{exc}（{exc.hint()}）")
            if idx % 25 == 0:
                log(f"    已完成 {idx}/{len(posts)} ...")
        if failed:
            log(f"    提示：{failed} 条帖子的洞察未取到，报告中的聚合指标已排除这些帖子")

    log("  · 读取账号级洞察 GET /me/threads_insights ...")
    until_ts = args.until_ts or int(time.time())
    since_ts = args.since_ts or (until_ts - args.window_days * 86400)
    user_insights: dict = {}
    try:
        user_insights = api.user_insights(
            metrics=args.user_metrics, since=since_ts, until=until_ts)
    except ThreadsError as exc:
        log(f"    ! 账号级洞察读取失败：{exc}（{exc.hint()}）")

    demographics: dict = {}
    if args.demographics:
        log("  · 读取粉丝画像 GET /me/threads_insights?metric=follower_demographics ...")
        try:
            demographics = api.user_insights(
                metrics="follower_demographics", breakdown=args.demographics)
        except ThreadsError as exc:
            log(f"    ! 粉丝画像读取失败：{exc}（{exc.hint()}）")

    return profile, posts, insights_by_id, user_insights, demographics


def run_pipeline(profile: dict, posts: List[dict], insights_by_id: dict,
                 user_insights: dict, demographics: dict, args) -> int:
    result = analyze(profile, posts, insights_by_id, user_insights, demographics,
                     tz_offset=args.tz_offset, top_n=args.top_n,
                     window_days=args.window_days)
    result["coverage"]["window_days"] = args.window_days

    os.makedirs(args.out_dir, exist_ok=True)
    records = result.pop("_records")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = os.path.join(args.out_dir, f"threads_{profile.get('username', 'tester')}_{stamp}")

    report_path = base + "_report.md"
    csv_path = base + "_posts.csv"
    json_path = base + "_raw.json"

    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(result))
    write_csv(csv_path, records, args.tz_offset)
    write_json(json_path, {
        "analysis": strip_private(result),
        "posts_raw": posts,
        "media_insights_raw": insights_by_id,
        "user_insights_raw": user_insights,
        "follower_demographics_raw": demographics,
    })

    print_console(result, args.tz_offset)
    print(f"报告已输出：\n  {report_path}\n  {csv_path}\n  {json_path}\n")
    return 0


def load_env_file(path: str = ".env") -> None:
    """极简 .env 读取：KEY=VALUE，忽略注释与引号。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def cmd_analyze(args) -> int:
    token = resolve_token(args)
    http = HttpClient(timeout=args.timeout_http, retries=args.retries,
                      delay=args.delay, quiet=args.quiet)
    api = ThreadsAPI(token, http)
    data = collect(api, args)
    log(f"  · 共发起 {http.calls} 次接口调用")
    return run_pipeline(*data, args)


# --------------------------------------------------------------------------
# demo：内置样例数据（字段结构来自官方文档示例）
# --------------------------------------------------------------------------

DEMO_PROFILE = {
    "id": "17841405793187218",
    "username": "threadsapitestuser",
    "name": "Threads API Test User",
    "threads_profile_picture_url": "https://scontent.cdninstagram.com/demo.jpg",
    "threads_biography": "Threads API 测试账号，用于验证读取与分析流程。",
    "is_verified": False,
}

DEMO_POSTS = [
    {"id": "17900000000000001", "media_product_type": "THREADS", "media_type": "TEXT_POST",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a1",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "今天把 Threads API 的读数流程跑通了 🎉 #threadsapi #自动化",
     "topic_tag": "Mondays", "timestamp": "2026-09-01T01:12:00+0000", "shortcode": "a1",
     "is_quote_post": False},
    {"id": "17900000000000002", "media_product_type": "THREADS", "media_type": "IMAGE",
     "media_url": "https://scontent.cdninstagram.com/demo1.jpg",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a2",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "新版本截图，看看排版效果 #产品 #design",
     "timestamp": "2026-09-03T09:40:00+0000", "shortcode": "a2", "is_quote_post": False},
    {"id": "17900000000000003", "media_product_type": "THREADS", "media_type": "VIDEO",
     "media_url": "https://video.cdninstagram.com/demo.mp4",
     "thumbnail_url": "https://scontent.cdninstagram.com/demo_thumb.jpg",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a3",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "30 秒讲完数据看板怎么用 #数据 #教程",
     "timestamp": "2026-09-05T12:05:00+0000", "shortcode": "a3", "is_quote_post": False},
    {"id": "17900000000000004", "media_product_type": "THREADS", "media_type": "TEXT_POST",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a4",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "问一句：你们更想看 API 教程还是数据复盘？",
     "timestamp": "2026-09-08T03:22:00+0000", "shortcode": "a4", "is_quote_post": False},
    {"id": "17900000000000005", "media_product_type": "THREADS", "media_type": "CAROUSEL_ALBUM",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a5",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "九月数据一览，5 张图讲清楚 #数据 #月报",
     "children": {"data": [{"id": "c1"}, {"id": "c2"}]},
     "timestamp": "2026-09-10T23:50:00+0000", "shortcode": "a5", "is_quote_post": False},
    {"id": "17900000000000006", "media_product_type": "THREADS", "media_type": "TEXT_POST",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a6",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "长文预警：从 0 到 1 搭建 Threads 数据管道的完整思路，含踩坑记录。",
     "link_attachment_url": "https://example.com/blog/threads-pipeline",
     "timestamp": "2026-09-14T06:30:00+0000", "shortcode": "a6", "is_quote_post": False},
    {"id": "17900000000000007", "media_product_type": "THREADS", "media_type": "REPOST_FACADE",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a7",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "", "reposted_post": "17900000000000099",
     "timestamp": "2026-09-16T10:00:00+0000", "shortcode": "a7", "is_quote_post": False},
    {"id": "17900000000000008", "media_product_type": "THREADS", "media_type": "TEXT_POST",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a8",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "数据看板更新：新增互动率与粉丝画像两个模块 #数据 #更新",
     "topic_tag": "BuildInPublic",
     "timestamp": "2026-09-19T14:18:00+0000", "shortcode": "a8", "is_quote_post": False},
    {"id": "17900000000000009", "media_product_type": "THREADS", "media_type": "IMAGE",
     "media_url": "https://scontent.cdninstagram.com/demo2.jpg",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a9",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "测试一下 spoiler 和新版编辑器 #update",
     "timestamp": "2026-09-22T02:44:00+0000", "shortcode": "a9", "is_quote_post": False},
    {"id": "17900000000000010", "media_product_type": "THREADS", "media_type": "TEXT_POST",
     "permalink": "https://www.threads.net/@threadsapitestuser/post/a10",
     "owner": {"id": "17841405793187218"}, "username": "threadsapitestuser",
     "text": "本周小结：播放量涨得最猛的是一条教程视频，评论区问得最多的是权限问题。",
     "timestamp": "2026-09-25T08:15:00+0000", "shortcode": "a10", "is_quote_post": False},
]

DEMO_METRICS = {
    "17900000000000001": {"views": 1820, "likes": 96, "replies": 12, "reposts": 4, "quotes": 1, "shares": 3},
    "17900000000000002": {"views": 2640, "likes": 152, "replies": 18, "reposts": 9, "quotes": 2, "shares": 6},
    "17900000000000003": {"views": 9860, "likes": 431, "replies": 57, "reposts": 41, "quotes": 8, "shares": 33},
    "17900000000000004": {"views": 1310, "likes": 41, "replies": 63, "reposts": 1, "quotes": 0, "shares": 1},
    "17900000000000005": {"views": 4210, "likes": 238, "replies": 21, "reposts": 17, "quotes": 3, "shares": 11},
    "17900000000000006": {"views": 5320, "likes": 187, "replies": 34, "reposts": 15, "quotes": 5, "shares": 19},
    "17900000000000007": {},
    "17900000000000008": {"views": 2980, "likes": 176, "replies": 14, "reposts": 12, "quotes": 2, "shares": 5},
    "17900000000000009": {"views": 1540, "likes": 63, "replies": 7, "reposts": 3, "quotes": 0, "shares": 2},
    "17900000000000010": {"views": 3360, "likes": 208, "replies": 26, "reposts": 11, "quotes": 4, "shares": 8},
}

DEMO_USER_INSIGHTS = {
    "data": [
        {"name": "views", "period": "day", "title": "views",
         "values": [{"value": 120, "end_time": "2026-09-24T08:00:00+0000"},
                    {"value": 180, "end_time": "2026-09-25T08:00:00+0000"},
                    {"value": 240, "end_time": "2026-09-26T08:00:00+0000"},
                    {"value": 205, "end_time": "2026-09-27T08:00:00+0000"}]},
        {"name": "likes", "period": "day", "total_value": {"value": 1592}},
        {"name": "replies", "period": "day", "total_value": {"value": 252}},
        {"name": "reposts", "period": "day", "total_value": {"value": 113}},
        {"name": "quotes", "period": "day", "total_value": {"value": 25}},
        {"name": "clicks", "period": "day", "link_total_values": [
            {"value": 148, "link_url": "https://example.com/blog/threads-pipeline"},
            {"value": 37, "link_url": "https://example.com/docs"},
        ]},
        {"name": "followers_count", "period": "day", "total_value": {"value": 4820}},
    ]
}

DEMO_DEMOGRAPHICS = {
    "data": [
        {"name": "follower_demographics", "period": "lifetime", "total_value": {
            "breakdowns": [
                {"dimension_keys": ["country"], "results": [
                    {"dimension_values": ["CN"], "value": 1840},
                    {"dimension_values": ["US"], "value": 760},
                    {"dimension_values": ["SG"], "value": 320},
                    {"dimension_values": ["JP"], "value": 260},
                ]},
                {"dimension_keys": ["age"], "results": [
                    {"dimension_values": ["25-34"], "value": 1610},
                    {"dimension_values": ["35-44"], "value": 980},
                    {"dimension_values": ["18-24"], "value": 640},
                ]},
            ]
        }},
    ]
}


def cmd_demo(args) -> int:
    """离线跑通完整分析链路，用来验证脚本和环境。"""
    insights_by_id = {
        pid: {k: {"name": k, "total": v} for k, v in metrics.items()}
        for pid, metrics in DEMO_METRICS.items()
    }
    demo_posts = [dict(p, timestamp=_demo_ts(p["timestamp"])) for p in DEMO_POSTS]
    data = (DEMO_PROFILE, demo_posts, insights_by_id, DEMO_USER_INSIGHTS,
            DEMO_DEMOGRAPHICS)
    log("  · 使用内置样例数据运行（不需要网络与令牌）")
    return run_pipeline(*data, args)


def _demo_ts(text: str) -> str:
    """把样例时间平移到当前日期附近，便于"最近 N 天"对比有数据。"""
    base = parse_ts(text)
    shift = datetime.now(timezone.utc) - parse_ts("2026-09-25T08:15:00+0000")
    return (base + shift).strftime("%Y-%m-%dT%H:%M:%S%z")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="threads_tester_analyzer",
        description="读取并分析 Threads 测试者（Threads Tester）账号数据",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python threads_tester_analyzer.py auth --client-id 990... --client-secret abc... "
               "--redirect-uri https://localhost:8443/callback\n"
               "  python threads_tester_analyzer.py analyze\n"
               "  python threads_tester_analyzer.py demo\n",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p):
        p.add_argument("--access-token", help="Threads 用户访问令牌")
        p.add_argument("--token-file", default=TOKEN_FILE,
                       help=f"令牌缓存文件（默认 {TOKEN_FILE}）")
        p.add_argument("--timeout-http", type=int, default=30, help="单次请求超时秒数")
        p.add_argument("--quiet", action="store_true", help="减少过程输出")
        p.add_argument("--out-dir", default="threads_output", help="报告输出目录")
        p.add_argument("--tz-offset", type=float, default=8.0,
                       help="本地时区相对 UTC 的小时偏移（默认 8，北京时间）")
        p.add_argument("--top-n", type=int, default=10, help="排行榜条数")

    p_auth = sub.add_parser("auth", help="走授权窗口获取测试者令牌")
    p_auth.add_argument("--client-id", help="Threads App ID（App Dashboard > App settings > Basic）")
    p_auth.add_argument("--client-secret", help="Threads App Secret")
    p_auth.add_argument("--redirect-uri", help="已登记的 OAuth 回调地址")
    p_auth.add_argument("--scope", default=DEFAULT_SCOPES, help=f"权限列表（默认 {DEFAULT_SCOPES}）")
    p_auth.add_argument("--state", help="防 CSRF 的 state 值")
    p_auth.add_argument("--code", help="已有授权码时直接传入，跳过等待回调")
    p_auth.add_argument("--manual", action="store_true", help="不启本地服务，改为手动粘贴 code")
    p_auth.add_argument("--listen", help="本地监听地址 host:port，默认取 --redirect-uri 的 host/port")
    p_auth.add_argument("--tls-cert", help="本地 https 服务使用的证书文件（自签即可）")
    p_auth.add_argument("--tls-key", help="证书私钥文件")
    p_auth.add_argument("--tls-self-signed", action="store_true",
                        help="自动生成自签证书，让 https 形式的本地回调可以直接跑（需 cryptography）")
    p_auth.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    p_auth.add_argument("--print-url-only", action="store_true", help="只打印授权链接")
    p_auth.add_argument("--no-long-lived", action="store_true", help="不换取 long-lived token")
    p_auth.add_argument("--timeout", type=int, default=300, help="等待回调的秒数")
    add_common(p_auth)

    p_ref = sub.add_parser("refresh", help="刷新 long-lived token")
    p_ref.add_argument("--timeout-http", type=int, default=30)
    p_ref.add_argument("--token-file", default=TOKEN_FILE)
    p_ref.add_argument("--access-token")
    p_ref.add_argument("--quiet", action="store_true")

    p_an = sub.add_parser("analyze", help="读取并分析测试者数据")
    p_an.add_argument("--max-posts", type=int, default=200, help="最多拉取多少条帖子")
    p_an.add_argument("--page-size", type=int, default=50, help="每页条数")
    p_an.add_argument("--since", help="帖子起始日期，如 2026-01-01")
    p_an.add_argument("--until", help="帖子结束日期，如 2026-09-28")
    p_an.add_argument("--window-days", type=int, default=30,
                      help="账号级洞察与环比的时间窗口天数")
    p_an.add_argument("--since-ts", type=int, help="账号级洞察起始 Unix 时间戳")
    p_an.add_argument("--until-ts", type=int, help="账号级洞察结束 Unix 时间戳")
    p_an.add_argument("--media-metrics", default=MEDIA_METRICS, help="帖子级指标列表")
    p_an.add_argument("--user-metrics", default=USER_METRICS_DEFAULT, help="账号级指标列表")
    p_an.add_argument("--demographics", choices=["country", "city", "age", "gender"],
                      help="额外拉取粉丝画像（需粉丝数 ≥ 100）")
    p_an.add_argument("--no-insights", action="store_true",
                      help="跳过帖子级洞察（只需 threads_basic 权限）")
    p_an.add_argument("--retries", type=int, default=4, help="失败重试次数")
    p_an.add_argument("--delay", type=float, default=0.3, help="每次请求之间的间隔秒数")
    add_common(p_an)

    p_demo = sub.add_parser("demo", help="用内置样例数据离线验证完整流程")
    p_demo.add_argument("--out-dir", default="threads_output")
    p_demo.add_argument("--tz-offset", type=float, default=8.0)
    p_demo.add_argument("--top-n", type=int, default=10)
    p_demo.add_argument("--window-days", type=int, default=30)
    p_demo.add_argument("--quiet", action="store_true")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    # Windows 控制台默认可能是 GBK，强制 UTF-8 避免中文输出乱码
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError, OSError):
            pass
    load_env_file()
    args = build_parser().parse_args(argv)
    handlers = {"auth": cmd_auth, "refresh": cmd_refresh,
                "analyze": cmd_analyze, "demo": cmd_demo}
    try:
        return handlers[args.command](args)
    except ThreadsError as exc:
        print(f"\n调用 Threads API 失败：{exc}\n建议：{exc.hint()}", file=sys.stderr)
        if exc.payload:
            print(f"原始返回：{json.dumps(exc.payload, ensure_ascii=False)[:800]}",
                  file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
