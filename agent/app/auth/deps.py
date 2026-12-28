from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable

from fastapi import Request, WebSocket

from app.auth.service import AuthService, Claims
from app.errors import ApiError
from app.state import AppState


def get_state(request: Request) -> AppState:
    return request.app.state.dudung


def _bearer(request: Request) -> str:
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer ") or not h[7:].strip():
        raise ApiError(401, "unauthorized", "Header Authorization Bearer wajib.")
    return h[7:].strip()


def require_user(request: Request) -> Claims:
    """Authenticated + agent not locked."""
    st = get_state(request)
    if st.locked:
        raise ApiError(403, "kill_switch_active", "Agent terkunci oleh kill switch.")
    return st.auth.decode(_bearer(request))


def require_user_allow_locked(request: Request) -> Claims:
    """For /api/kill-switch/unlock only: token must be valid for the *current* epoch."""
    return get_state(request).auth.decode(_bearer(request))


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def authenticate_ws(ws: WebSocket) -> Claims | None:
    """Accept the socket, then validate; on failure close with the contract's code and return None."""
    st: AppState = ws.app.state.dudung
    auth: AuthService = st.auth
    await ws.accept()
    if st.locked:
        await ws.close(code=4001, reason="kill_switch")
        return None
    params = ws.query_params
    claims: Claims | None = None
    try:
        if ticket := params.get("ticket"):
            claims = auth.consume_ticket(ticket)
        elif (tok := params.get("token")) and st.settings.allow_ws_query_token:
            claims = auth.decode(tok)
    except ApiError as e:
        await ws.close(code=4408 if e.code == "token_expired" else 4401, reason=e.code)
        return None
    if claims is None or claims.exp <= time.time():
        await ws.close(code=4401, reason="unauthorized")
        return None
    return claims


async def expiry_watchdog(ws: WebSocket, claims: Claims) -> None:
    """Close the socket with 4408 when the session JWT expires."""
    await asyncio.sleep(max(0.0, claims.exp - time.time()))
    try:
        await ws.close(code=4408, reason="token_expired")
    except Exception:
        pass


Sender = Callable[[dict], Awaitable[None]]

