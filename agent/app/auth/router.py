from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.auth.deps import client_ip, get_state, require_user
from app.auth.service import Claims, iso_utc

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=80)


@router.post("/login")
async def login(body: LoginRequest, request: Request) -> dict:
    st = get_state(request)
    st.auth.verify_pin(body.pin, client_ip(request))
    token, exp, ttl = st.auth.issue_token(body.device_name)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": iso_utc(exp),
        "expires_in": ttl,
    }


@router.get("/me")
async def me(claims: Claims = Depends(require_user)) -> dict:
    return {"sub": claims.sub, "expires_at": iso_utc(claims.exp), "device_name": claims.device_name}


@router.post("/ws-ticket")
async def ws_ticket(request: Request, claims: Claims = Depends(require_user)) -> dict:
    return {"ticket": get_state(request).auth.issue_ticket(claims), "expires_in": 30}


@router.post("/logout", status_code=204)
async def logout(request: Request, claims: Claims = Depends(require_user)) -> Response:
    st = get_state(request)
    st.revoked_jtis.add(claims.jti)
    await st.connections.close_jti(claims.jti, 4401, "logout")
    return Response(status_code=204)
