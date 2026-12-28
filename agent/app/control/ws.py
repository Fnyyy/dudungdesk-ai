from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth.deps import authenticate_ws, expiry_watchdog
from app.control.events import ControlError, Dispatcher, RateLimiter
from app.screen import capture

log = logging.getLogger("dudung.control")
router = APIRouter()

MOVE_HZ = 120
MSG_LIMIT = 60  # non-move events per second
CLOSE_AFTER_VIOLATIONS = 30  # within VIOLATION_WINDOW seconds
VIOLATION_WINDOW = 5.0
PING_S = 15.0


def build_dispatcher(st) -> Dispatcher:
    """Overridable factory (tests inject a fake driver via app.state.dudung.dispatcher_factory)."""
    factory = getattr(st, "dispatcher_factory", None)
    if factory:
        return factory(st)
    from app.control.clipboard import WinClipboard
    from app.control.input_driver import PynputDriver

    try:
        clip = WinClipboard()
    except Exception:
        clip = None
    return Dispatcher(PynputDriver(), clip, capture.list_monitors, lambda: st.active_monitor)


@router.websocket("/ws/control")
async def control_ws(ws: WebSocket) -> None:
    claims = await authenticate_ws(ws)
    if claims is None:
        return
    st = ws.app.state.dudung
    try:
        disp = build_dispatcher(st)
        mons = disp.get_monitors()
    except Exception as e:
        await ws.send_text(json.dumps({"type": "error", "code": "input_failed", "message": str(e)}))
        await ws.close(code=1011)
        return

    conn = await st.connections.register("control", ws, claims.jti, single=True)
    send_lock = asyncio.Lock()

    async def send(obj: dict) -> None:
        async with send_lock:
            await ws.send_text(json.dumps(obj))

    async def flusher() -> None:
        while True:
            await asyncio.sleep(1 / MOVE_HZ)
            try:
                disp.flush_moves()
            except Exception as e:
                log.warning("flush gagal: %r", e)

    async def pinger() -> None:
        while True:
            await asyncio.sleep(PING_S)
            await send({"type": "ping", "t": int(time.time() * 1000)})

    bg = [asyncio.create_task(flusher()), asyncio.create_task(pinger()),
          asyncio.create_task(expiry_watchdog(ws, claims))]
    limiter = RateLimiter(MSG_LIMIT)
    violations: list[float] = []
    try:
        m = disp._monitor(None)
        await send({"type": "hello", "screen": {"width": m.width, "height": m.height}, "max_rate_hz": MOVE_HZ})
        while True:
            try:
                raw = json.loads(await ws.receive_text())
                if not isinstance(raw, dict):
                    raise ValueError("pesan harus objek JSON")
            except WebSocketDisconnect:
                break
            except ValueError as e:
                await send({"type": "error", "code": "invalid_event", "message": str(e)})
                continue
            t = raw.get("type")
            if t == "pong":
                continue
            if t != "mouse_move" and not limiter.allow():
                now = time.monotonic()
                violations = [v for v in violations if now - v < VIOLATION_WINDOW] + [now]
                await send({"type": "error", "id": raw.get("id"), "code": "rate_limited", "message": "Terlalu cepat."})
                if len(violations) > CLOSE_AFTER_VIOLATIONS:
                    await ws.close(code=4429, reason="rate_limited")
                    break
                continue
            try:
                eid = await disp.handle(raw)
            except ControlError as e:
                await send({"type": "error", "id": e.id, "code": e.code, "message": e.message})
                continue
            if eid is not None:
                await send({"type": "ack", "id": eid})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        for t in bg:
            t.cancel()
        st.connections.unregister(conn)
        with contextlib.suppress(Exception):
            disp.flush_moves()
            await ws.close()
