from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass, field

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth.deps import authenticate_ws, expiry_watchdog
from app.screen import capture
from app.screen.capture import CaptureWorker, Monitor
from app.screen.protocol import (
    PRESETS, SEQ_MOD, StreamConfig, apply_config, in_flight, pack_frame,
)

log = logging.getLogger("dudung.screen")
router = APIRouter()

MAX_IN_FLIGHT = 3
HEARTBEAT_FRAME_S = 2.0
PING_S = 15.0
STALL_S = 5.0


def produce_frame(cfg: StreamConfig, prev_digest: bytes | None, force: bool):
    """Runs on the capture thread. Returns (digest, encoded | None); None = unchanged."""
    g = capture.grab(cfg.monitor)
    if not force and g.digest == prev_digest:
        return g.digest, None
    return g.digest, capture.encode(g.image, cfg)


def get_monitors() -> list[Monitor]:
    return capture.list_monitors()


@dataclass
class Session:
    cfg: StreamConfig
    seq: int = 0
    acked: int = 0
    paused: bool = False
    force: bool = True
    last_ack_at: float = field(default_factory=time.monotonic)
    last_send_at: float = 0.0


async def _on_thread(worker: CaptureWorker, fn, *args):
    return await asyncio.wrap_future(worker.run(fn, *args))


@router.websocket("/ws/screen")
async def screen_ws(ws: WebSocket) -> None:
    claims = await authenticate_ws(ws)
    if claims is None:
        return
    st = ws.app.state.dudung
    conn = await st.connections.register("screen", ws, claims.jti, single=True)
    worker = CaptureWorker()
    send_lock = asyncio.Lock()
    watchdog = asyncio.create_task(expiry_watchdog(ws, claims))

    async def send_json(obj: dict) -> None:
        async with send_lock:
            await ws.send_text(json.dumps(obj))

    async def send_bytes(b: bytes) -> None:
        async with send_lock:
            await ws.send_bytes(b)

    try:
        monitors = await _on_thread(worker, get_monitors)
        name = st.settings.default_quality if st.settings.default_quality in PRESETS else "medium"
        mon = st.active_monitor if 1 <= st.active_monitor <= len(monitors) else 1
        sess = Session(StreamConfig.from_preset(name, monitor=mon))
        await send_json({
            "type": "hello", "monitors": [m.public() for m in monitors],
            "active_monitor": sess.cfg.monitor, **sess.cfg.public(),
        })

        async def receiver() -> None:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                    if not isinstance(msg, dict):
                        raise ValueError("pesan harus objek JSON")
                except WebSocketDisconnect:
                    return
                except ValueError as e:  # includes JSONDecodeError
                    await send_json({"type": "error", "code": "invalid_message", "message": str(e)})
                    continue
                t = msg.get("type")
                if t == "ack":
                    seq = msg.get("seq")
                    if isinstance(seq, int) and 0 <= seq < SEQ_MOD:
                        # ignore acks from the future (> seq sent)
                        if in_flight(sess.seq, seq) < SEQ_MOD // 2:
                            sess.acked = seq
                        sess.last_ack_at = time.monotonic()
                elif t == "config":
                    try:
                        sess.cfg = apply_config(sess.cfg, msg, len(monitors))
                    except ValueError as e:
                        await send_json({"type": "error", "code": "invalid_config", "message": str(e)})
                        continue
                    st.active_monitor = sess.cfg.monitor
                    sess.force = True
                    await send_json({"type": "config_applied", **sess.cfg.public()})
                elif t == "pause":
                    sess.paused = True
                elif t == "resume":
                    sess.paused = False
                    sess.force = True
                elif t == "pong":
                    pass
                else:
                    await send_json({"type": "error", "code": "invalid_message", "message": f"type '{t}' tidak dikenal"})

        async def sender() -> None:
            prev_digest: bytes | None = None
            cached: tuple[bytes, int, int, int] | None = None
            last_ping = time.monotonic()
            while True:
                t0 = time.monotonic()
                if t0 - last_ping >= PING_S:
                    last_ping = t0
                    await send_json({"type": "ping", "t": int(time.time() * 1000)})
                if sess.paused:
                    await asyncio.sleep(0.1)
                    continue
                if in_flight(sess.seq, sess.acked) > MAX_IN_FLIGHT:
                    # client not acking: drop frames; after STALL_S degrade to 1 frame / 2 s
                    if not (t0 - sess.last_ack_at > STALL_S and t0 - sess.last_send_at >= HEARTBEAT_FRAME_S):
                        await asyncio.sleep(0.02)
                        continue
                force = sess.force
                sess.force = False
                try:
                    prev_digest, enc = await _on_thread(worker, produce_frame, sess.cfg, prev_digest, force)
                except Exception as e:  # capture can fail on locked desktop / UAC
                    log.warning("capture gagal: %s", e)
                    await send_json({"type": "error", "code": "capture_failed", "message": str(e)})
                    await asyncio.sleep(1.0)
                    sess.force = True
                    continue
                if enc is not None:
                    cached = enc
                elif cached is None or t0 - sess.last_send_at < HEARTBEAT_FRAME_S:
                    await asyncio.sleep(max(0.0, 1 / sess.cfg.fps - (time.monotonic() - t0)))
                    continue
                payload, w, h, fmt = cached
                sess.seq = (sess.seq + 1) % SEQ_MOD
                sess.last_send_at = time.monotonic()
                await send_bytes(pack_frame(fmt, w, h, sess.seq, payload))
                await asyncio.sleep(max(0.0, 1 / sess.cfg.fps - (time.monotonic() - t0)))

        tasks = [asyncio.create_task(receiver()), asyncio.create_task(sender())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in done:
            if (exc := t.exception()) and not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
                log.warning("screen ws berakhir: %r", exc)
    except WebSocketDisconnect:
        pass
    finally:
        watchdog.cancel()
        st.connections.unregister(conn)
        worker.close()
        with contextlib.suppress(Exception):
            await ws.close()
