from __future__ import annotations

import asyncio
import contextlib
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.ai.orchestrator import ChatRequest
from app.auth.deps import authenticate_ws, expiry_watchdog
from app.security.hitl import ApprovalError

log = logging.getLogger("dudung.chat.ws")
router = APIRouter()


@router.websocket("/ws/chat")
async def chat_ws(ws: WebSocket) -> None:
    claims = await authenticate_ws(ws)
    if claims is None:
        return
    st = ws.app.state.dudung
    conn = await st.connections.register("chat", ws, claims.jti)
    send_lock = asyncio.Lock()
    my_runs: set[asyncio.Task] = set()
    my_run_ids: set[str] = set()
    watchdog = asyncio.create_task(expiry_watchdog(ws, claims))

    async def send(obj: dict) -> None:
        async with send_lock:
            await ws.send_text(json.dumps(obj, ensure_ascii=False))

    async def emit(obj: dict) -> None:
        if obj.get("run_id"):
            my_run_ids.add(obj["run_id"])
        await send(obj)

    async def err(code: str, message: str, fatal: bool = False, **extra) -> None:
        await send({"type": "error", "code": code, "message": message, "fatal": fatal, **extra})

    try:
        while True:
            try:
                msg = json.loads(await ws.receive_text())
                if not isinstance(msg, dict):
                    raise ValueError("pesan harus objek JSON")
            except WebSocketDisconnect:
                break
            except ValueError as e:
                await err("bad_request", str(e))
                continue
            t = msg.get("type")
            if t == "chat":
                try:
                    req = ChatRequest.model_validate(msg)
                except ValidationError as e:
                    await err("validation_error", "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3]))
                    continue
                task = asyncio.create_task(st.chat.run(req, claims.jti, emit))
                my_runs.add(task)
                task.add_done_callback(my_runs.discard)
            elif t == "cancel":
                rid = msg.get("run_id")
                if isinstance(rid, str) and st.chat.run_owner.get(rid) == claims.jti:
                    st.chat.cancel(rid)
                else:
                    await err("not_found", "run_id tidak dikenal.")
            elif t == "approval":
                try:
                    a = st.broker.resolve(str(msg.get("request_id", "")), str(msg.get("decision", "")), claims.jti)
                except ApprovalError as e:
                    code = "approval_already_resolved" if e.code == "approval_already_resolved" else e.code
                    await err(code, e.message, request_id=msg.get("request_id"))
                else:
                    st.audit.write(
                        "approval_decision", tool=a.tool, risk=a.risk, decision=a.decision,
                        run_id=a.run_id, request_id=a.request_id, via="ws",
                    )
            elif t == "ping":
                await send({"type": "pong"})
            else:
                await err("bad_request", f"type '{t}' tidak dikenal")
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        # socket gone: stop its runs (pending approvals become denied, nothing executes)
        st.chat.cancel_runs_of(my_run_ids)
        for task in list(my_runs):
            task.cancel()
        await asyncio.gather(*my_runs, return_exceptions=True)
        watchdog.cancel()
        st.connections.unregister(conn)
        with contextlib.suppress(Exception):
            await ws.close()
