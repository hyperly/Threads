"""Signed public asset delivery endpoint for console previews & Threads Graph API IMAGE ingestion."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Response, status

from app.services.object_storage import AssetStorage, verify_signed_asset_token

router = APIRouter(prefix="/assets", tags=["assets"])


def _serve_signed_png(token: str, expected_filename: str | None = None) -> Response:
    object_key = verify_signed_asset_token(token)
    if object_key is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="签名资产链接无效或已过期")
    if expected_filename is not None and Path(object_key).name != expected_filename:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="签名资产文件名不匹配")

    storage = AssetStorage()
    data = storage.read_local_bytes(object_key)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资产文件不存在")

    return Response(
        content=data,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/signed/{token}")
def fetch_signed_asset(token: str) -> Response:
    """Serve a PNG asset using a short-lived HMAC-signed token."""
    return _serve_signed_png(token)


@router.get("/signed/{token}/{filename}")
def fetch_signed_asset_with_filename(token: str, filename: str) -> Response:
    """Serve a PNG asset with explicit `.png` suffix for Threads Graph API IMAGE crawler & browser downloads."""
    return _serve_signed_png(token, expected_filename=filename)
