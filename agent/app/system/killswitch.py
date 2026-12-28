from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.auth.deps import client_ip, get_state, require_user, require_user_allow_locked
from app.auth.service import Claims
from app.errors import ApiError

router = APIRouter(prefix="/api/kill-switch", tags=["kill-switch"])


class KillBody(BaseModel):
    reason: str | None = Field(default=None, max_length=200)
    lock_screen: bool = False


class UnlockBody(BaseModel):
    pin: str = Field(min_length=1, max_length=128)


@router.post("")
async def kill_switch(request: Request, body: KillBody | None = None, _: Claims = Depends(require_user)) -> dict:
    st = get_state(request)
    body = body or KillBody()
    result = await st.engage_kill_switch(body.reason, "api")
    if body.lock_screen:
        try:  # the switch is already engaged; a failed screen lock must not turn it into an error
            await asyncio.to_thread(st.lock_screen)
        except Exception:
            st.audit.write("lock_screen_failed", source="kill_switch")
    return {"ok": True, **result, "locked": True}


@router.post("/unlock")
async def unlock(body: UnlockBody, request: Request, claims: Claims = Depends(require_user_allow_locked)) -> dict:
    """Needs a JWT issued *after* the kill switch plus the PIN again; login alone never unlocks."""
    st = get_state(request)
    if not st.locked:
        raise ApiError(409, "conflict", "Agent tidak sedang terkunci.")
    st.auth.verify_pin(body.pin, client_ip(request))
    st.unlock()
    st.audit.write("unlock", jti=claims.jti)
    return {"ok": True, "locked": False}
