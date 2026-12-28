from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, Response

from app.auth.deps import require_user
from app.errors import ApiError
from app.screen import capture

router = APIRouter(prefix="/api/screen", tags=["screen"], dependencies=[Depends(require_user)])


@router.get("/snapshot")
async def snapshot(
    monitor: int = Query(1, ge=1),
    format: str = Query("jpeg", pattern="^(jpeg|webp)$"),
    quality: int = Query(80, ge=10, le=100),
    scale: float = Query(1.0, ge=0.25, le=1.0),
) -> Response:
    try:
        data, w, h, _ = await asyncio.to_thread(capture.snapshot_bytes, monitor, format, quality, scale)
    except Exception as e:
        raise ApiError(500, "capture_failed", f"Gagal menangkap layar: {e}")
    return Response(
        data,
        media_type=f"image/{format}",
        headers={"X-Screen-Width": str(w), "X-Screen-Height": str(h)},
    )
