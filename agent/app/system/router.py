from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, model_validator

from app.auth.deps import get_state, require_user
from app.auth.service import Claims
from app.errors import ApiError
from app.system import monitor, windows

router = APIRouter(prefix="/api/system", tags=["system"])


class VolumeBody(BaseModel):
    level: float | None = Field(default=None, ge=0, le=1)
    delta: float | None = Field(default=None, ge=-1, le=1)
    muted: bool | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "VolumeBody":
        if sum(v is not None for v in (self.level, self.delta, self.muted)) != 1:
            raise ValueError("Isi tepat satu dari: level, delta, muted")
        return self


async def _run(fn, *args):
    try:
        return await asyncio.to_thread(fn, *args)
    except windows.SystemUnavailable as exc:
        raise ApiError(503, "system_unavailable", str(exc)) from exc


@router.get("/stats")
async def stats(_: Claims = Depends(require_user)) -> dict:
    return await asyncio.to_thread(monitor.stats)


@router.get("/processes")
async def processes(limit: int = Query(15, ge=1, le=100), _: Claims = Depends(require_user)) -> dict:
    return {"items": await asyncio.to_thread(monitor.processes, limit)}


@router.get("/volume")
async def get_volume(request: Request, _: Claims = Depends(require_user)) -> dict:
    backend = get_state(request).volume
    return await _run(windows.apply_volume, backend, None, None, None)


@router.post("/volume")
async def set_volume(body: VolumeBody, request: Request, claims: Claims = Depends(require_user)) -> dict:
    st = get_state(request)
    result = await _run(windows.apply_volume, st.volume, body.level, body.delta, body.muted)
    st.audit.write("volume", jti=claims.jti, **body.model_dump(exclude_none=True), result=result)
    return result


@router.post("/lock")
async def lock(request: Request, claims: Claims = Depends(require_user)) -> dict:
    st = get_state(request)
    st.audit.write("lock_screen", jti=claims.jti)
    ok = await _run(st.lock_screen)
    if not ok:
        raise ApiError(500, "internal_error", "LockWorkStation gagal.")
    return {"ok": True}
