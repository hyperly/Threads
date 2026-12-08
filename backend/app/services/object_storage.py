"""Tenant-isolated object storage (S3 / Cloudflare R2 + local disk) with short-lived signed public URLs.

Solves §2.10 & §2.1: chat screenshots and profile cards get tenant-prefixed keys
(`tenants/{tenant_id}/assets/{filename}`) and short-lived fetchable HTTPS URLs so Threads Graph API
can actually publish IMAGE containers instead of falling back to plain TEXT.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

import httpx

from app.core.config import settings
from app.core.tenancy import DEFAULT_TENANT_ID

SIGNED_ASSET_PREFIX = "/api/v1/assets/signed/"


@dataclass(frozen=True)
class StoredAsset:
    object_key: str  # e.g. tenants/org_default/assets/chat-log-abcd1234.png
    url: str  # Console preview URL (signed path or S3 presigned URL)
    local_path: Path | None = None


def _signing_key() -> bytes:
    raw = (settings.api_session_secret or settings.app_encryption_key or "threads-asset-signing-dev").encode("utf-8")
    return hashlib.sha256(b"threads-asset-url-v1:" + raw).digest()


def mint_signed_asset_token(object_key: str, *, ttl_seconds: int | None = None, now_ts: int | None = None) -> str:
    """Create a URL-safe HMAC-signed expiring token encoding the exact object_key."""
    ttl = max(60, int(ttl_seconds if ttl_seconds is not None else settings.asset_signed_url_ttl_seconds))
    exp = int(now_ts if now_ts is not None else time.time()) + ttl
    payload = f"{object_key}|{exp}".encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"{payload_b64}.{sig}"


def verify_signed_asset_token(token: str, *, now_ts: int | None = None) -> str | None:
    """Validate token signature and expiry; return object_key if valid else None."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        object_key, exp_str = decoded.rsplit("|", 1)
        exp = int(exp_str)
    except Exception:
        return None
    ref_now = int(now_ts if now_ts is not None else time.time())
    if ref_now > exp:
        return None
    # Defense-in-depth: disallow path traversal segments
    if ".." in object_key or object_key.startswith("/") or "\\" in object_key:
        return None
    return object_key


def _aws_sigv4_sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _aws_sigv4_signing_key(secret: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _aws_sigv4_sign(("AWS4" + secret).encode("utf-8"), date_stamp)
    k_region = _aws_sigv4_sign(k_date, region)
    k_service = _aws_sigv4_sign(k_region, service)
    return _aws_sigv4_sign(k_service, "aws4_request")


def build_s3_presigned_get_url(
    object_key: str,
    *,
    ttl_seconds: int = 900,
    now: datetime | None = None,
) -> str:
    """Pure-Python AWS SigV4 presigned GET URL generator (compatible with AWS S3, Cloudflare R2, MinIO)."""
    endpoint = settings.s3_endpoint_url.rstrip("/")
    bucket = settings.s3_bucket_name.strip()
    region = (settings.s3_region or "auto").strip()
    access_key = settings.s3_access_key_id.strip()
    secret_key = settings.s3_secret_access_key.strip()
    if not (endpoint and bucket and access_key and secret_key):
        raise RuntimeError("S3/R2 存储未配置完整（需要 S3_ENDPOINT_URL / S3_BUCKET_NAME / S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY）")

    now_dt = now or datetime.now(timezone.utc)
    amz_date = now_dt.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now_dt.strftime("%Y%m%d")

    parsed = urlparse(endpoint)
    host = parsed.netloc
    canonical_uri = f"/{quote(bucket, safe='')}/{quote(object_key.lstrip('/'), safe='/')}"
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    query_params = [
        ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
        ("X-Amz-Credential", f"{access_key}/{credential_scope}"),
        ("X-Amz-Date", amz_date),
        ("X-Amz-Expires", str(max(60, min(604800, ttl_seconds)))),
        ("X-Amz-SignedHeaders", "host"),
    ]
    canonical_qs = urlencode(query_params, quote_via=quote)
    canonical_headers = f"host:{host}\n"
    canonical_request = "\n".join(
        ["GET", canonical_uri, canonical_qs, canonical_headers, "host", "UNSIGNED-PAYLOAD"]
    )
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _aws_sigv4_signing_key(secret_key, date_stamp, region, "s3")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    base = (settings.s3_public_base_url or endpoint).rstrip("/")
    return f"{base}{canonical_uri}?{canonical_qs}&X-Amz-Signature={signature}"


def _s3_put_object(object_key: str, data: bytes, *, content_type: str = "image/png", http_client: httpx.Client | None = None) -> None:
    """Upload PNG bytes to S3 / Cloudflare R2 using AWS SigV4 signed PUT."""
    endpoint = settings.s3_endpoint_url.rstrip("/")
    bucket = settings.s3_bucket_name.strip()
    region = (settings.s3_region or "auto").strip()
    access_key = settings.s3_access_key_id.strip()
    secret_key = settings.s3_secret_access_key.strip()

    now_dt = datetime.now(timezone.utc)
    amz_date = now_dt.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now_dt.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(data).hexdigest()

    parsed = urlparse(endpoint)
    host = parsed.netloc
    canonical_uri = f"/{quote(bucket, safe='')}/{quote(object_key.lstrip('/'), safe='/')}"
    canonical_headers = f"content-type:{content_type}\nhost:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n"
    signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join(["PUT", canonical_uri, "", canonical_headers, signed_headers, payload_hash])
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _aws_sigv4_signing_key(secret_key, date_stamp, region, "s3")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    client = http_client or httpx.Client(timeout=30.0)
    close_after = http_client is None
    try:
        resp = client.put(
            f"{endpoint}{canonical_uri}",
            content=data,
            headers={
                "Content-Type": content_type,
                "x-amz-content-sha256": payload_hash,
                "x-amz-date": amz_date,
                "Authorization": auth_header,
            },
        )
        resp.raise_for_status()
    finally:
        if close_after:
            client.close()


class AssetStorage:
    """Unified tenant-prefixed PNG asset storage supporting S3/R2 and signed local storage."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or Path(settings.rendered_assets_dir)

    def build_object_key(self, filename: str, *, tenant_id: str | None = None) -> str:
        safe_tid = (tenant_id or DEFAULT_TENANT_ID).strip().replace("/", "_").replace("..", "_")
        safe_name = Path(filename).name
        return f"tenants/{safe_tid}/assets/{safe_name}"

    def local_path_for_key(self, object_key: str) -> Path:
        root = self.base_dir.resolve()
        candidate = (root / object_key).resolve()
        if not str(candidate).startswith(str(root)):
            raise ValueError("Invalid asset object key")
        return candidate

    def put_png(
        self,
        filename: str,
        data: bytes,
        *,
        tenant_id: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> StoredAsset:
        object_key = self.build_object_key(filename, tenant_id=tenant_id)
        backend = (settings.asset_storage_backend or "local").strip().lower()

        if backend == "s3":
            _s3_put_object(object_key, data, content_type="image/png", http_client=http_client)
            signed_url = build_s3_presigned_get_url(object_key, ttl_seconds=settings.asset_signed_url_ttl_seconds)
            return StoredAsset(object_key=object_key, url=signed_url, local_path=None)

        dest = self.local_path_for_key(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        token = mint_signed_asset_token(object_key)
        safe_name = Path(object_key).name
        return StoredAsset(object_key=object_key, url=f"{SIGNED_ASSET_PREFIX}{token}/{safe_name}", local_path=dest)

    def read_local_bytes(self, object_key: str) -> bytes | None:
        path = self.local_path_for_key(object_key)
        if path.is_file():
            return path.read_bytes()
        # Backward compatibility for legacy flat files under rendered_assets/<name>.png
        flat = (self.base_dir / Path(object_key).name).resolve()
        if flat.is_file() and str(flat).startswith(str(self.base_dir.resolve())):
            return flat.read_bytes()
        return None


def resolve_public_image_url(
    rendered_asset_url: str | None,
    *,
    ttl_seconds: int = 900,
) -> str | None:
    """Resolve a stored rendered_asset_url into a Threads-fetchable public HTTP(S) image_url.

    - Already an http(s):// PNG URL -> returned as-is (or re-signed if S3 object key).
    - Relative signed URL (`/api/v1/assets/signed/<token>`) or legacy `/assets/<file>.png` ->
      combined with `PUBLIC_API_BASE_URL` (or S3 presigned URL when S3 backend is active).
    - Non-image `.html` URLs -> returns None (never sent as Threads IMAGE).
    """
    if not rendered_asset_url:
        return None
    raw = rendered_asset_url.strip()
    if raw.lower().endswith(".html"):
        return None

    if raw.startswith("http://") or raw.startswith("https://"):
        return raw

    # Extract object_key if signed local URL or tenant key
    object_key: str | None = None
    if raw.startswith(SIGNED_ASSET_PREFIX):
        rest = raw[len(SIGNED_ASSET_PREFIX):]
        tok = rest.split("/", 1)[0]
        object_key = verify_signed_asset_token(tok)
        if object_key is None:
            return None
    elif raw.startswith("tenants/"):
        object_key = raw
    elif raw.startswith("/assets/") and raw.lower().endswith(".png"):
        object_key = f"tenants/{DEFAULT_TENANT_ID}/assets/{Path(raw).name}"

    if object_key is None:
        return None

    backend = (settings.asset_storage_backend or "local").strip().lower()
    if backend == "s3":
        return build_s3_presigned_get_url(object_key, ttl_seconds=ttl_seconds)

    public_base = (settings.public_api_base_url or "").strip().rstrip("/")
    if not public_base:
        return None
    fresh_token = mint_signed_asset_token(object_key, ttl_seconds=ttl_seconds)
    safe_name = Path(object_key).name
    return f"{public_base}{SIGNED_ASSET_PREFIX}{fresh_token}/{safe_name}"
