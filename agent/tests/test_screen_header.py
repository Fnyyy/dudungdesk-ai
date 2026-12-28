from __future__ import annotations

import struct
import time

import pytest

from app.screen import capture, ws as screen_ws
from app.screen.capture import Monitor
from app.screen.protocol import (
    FMT_JPEG, FMT_WEBP, HEADER_SIZE, PRESETS, SEQ_MOD, StreamConfig, apply_config, in_flight,
    pack_frame, unpack_frame,
)
from tests.conftest import login, ticket


# ---- header ----------------------------------------------------------------
def test_header_is_10_bytes_big_endian():
    assert HEADER_SIZE == 10
    f = pack_frame(FMT_WEBP, 1280, 720, 0x01020304, b"IMG")
    assert f[:10] == bytes([1, 1, 0x05, 0x00, 0x02, 0xD0, 0x01, 0x02, 0x03, 0x04])
    meta, payload = unpack_frame(f)
    assert meta == {"version": 1, "format": 1, "width": 1280, "height": 720, "seq": 0x01020304}
    assert payload == b"IMG"


def test_header_seq_wraps_and_validates():
    assert unpack_frame(pack_frame(FMT_JPEG, 10, 10, SEQ_MOD + 5, b""))[0]["seq"] == 5
    with pytest.raises(ValueError):
        pack_frame(9, 10, 10, 1, b"")
    with pytest.raises(ValueError):
        pack_frame(FMT_JPEG, 70000, 10, 1, b"")
    with pytest.raises(ValueError):
        unpack_frame(b"\x01\x00")


def test_in_flight_handles_wraparound():
    assert in_flight(10, 7) == 3
    assert in_flight(2, SEQ_MOD - 2) == 4


# ---- presets / config ------------------------------------------------------
def test_presets_match_contract():
    assert PRESETS["low"] == {"quality": 40, "scale": 0.5, "fps": 8}
    assert PRESETS["medium"] == {"quality": 65, "scale": 0.75, "fps": 15}
    assert PRESETS["high"] == {"quality": 85, "scale": 1.0, "fps": 24}


def test_apply_config_preset_then_override():
    cur = StreamConfig.from_preset("medium")
    new = apply_config(cur, {"quality": "low"}, 2)
    assert (new.quality, new.scale, new.fps) == (40, 0.5, 8)
    new = apply_config(new, {"fps": 12, "format": "webp", "monitor": 2}, 2)
    assert (new.fps, new.format, new.monitor, new.quality_name) == (12, "webp", 2, "low")
    # partial message leaves the rest untouched
    assert apply_config(new, {}, 2) == new


@pytest.mark.parametrize("msg", [
    {"quality": "ultra"}, {"fps": 0}, {"fps": 31}, {"fps": True}, {"scale": 0.1}, {"scale": 2},
    {"format": "png"}, {"monitor": 3}, {"monitor": 0},
])
def test_apply_config_rejects_bad_values(msg):
    with pytest.raises(ValueError):
        apply_config(StreamConfig.from_preset("medium"), msg, 2)


# ---- encoding (real Pillow, synthetic image) -------------------------------
def test_encode_scales_and_picks_format():
    from PIL import Image

    img = Image.new("RGB", (400, 200), (10, 120, 200))
    data, w, h, fmt = capture.encode(img, StreamConfig.from_preset("low"))
    assert (w, h, fmt) == (200, 100, FMT_JPEG) and data[:2] == b"\xff\xd8"
    data, w, h, fmt = capture.encode(img, StreamConfig.from_preset("high", format="webp"))
    assert (w, h, fmt) == (400, 200, FMT_WEBP) and data[:4] == b"RIFF"


def test_real_capture_roundtrip():
    try:
        mons = capture.list_monitors()
        g = capture.grab(1)
    except Exception as e:  # no desktop session (CI)
        pytest.skip(f"tidak ada layar: {e}")
    assert mons and mons[0].width > 0
    data, w, h, _ = capture.encode(g.image, StreamConfig.from_preset("low"))
    assert w > 0 and h > 0 and len(data) > 100
    assert len(g.digest) == 8


# ---- WebSocket protocol with a fake capture backend ------------------------
@pytest.fixture
def fake_capture(monkeypatch):
    state = {"calls": 0, "same": False}

    def produce(cfg, prev, force):
        state["calls"] += 1
        digest = b"same0000" if state["same"] else state["calls"].to_bytes(8, "big")
        if not force and digest == prev:
            return digest, None
        return digest, (b"PAYLOAD%d" % state["calls"], 64, 32, FMT_JPEG)

    monkeypatch.setattr(screen_ws, "produce_frame", produce)
    monkeypatch.setattr(screen_ws, "get_monitors", lambda: [Monitor(1, 0, 0, 1920, 1080, True)])
    return state


def _connect(client):
    return client.websocket_connect(f"/ws/screen?ticket={ticket(client, login(client))}")


def test_ws_hello_then_binary_frames(client, fake_capture):
    with _connect(client) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["monitors"][0]["width"] == 1920
        assert hello["quality"] == "medium" and hello["fps"] == 15 and hello["format"] == "jpeg"
        meta, payload = unpack_frame(ws.receive_bytes())
        assert meta["seq"] == 1 and (meta["width"], meta["height"]) == (64, 32)
        assert payload.startswith(b"PAYLOAD")
        ws.send_json({"type": "ack", "seq": 1})
        assert unpack_frame(ws.receive_bytes())[0]["seq"] == 2


def test_ws_backpressure_stops_after_three_unacked(client, fake_capture):
    with _connect(client) as ws:
        ws.receive_json()
        seqs = [unpack_frame(ws.receive_bytes())[0]["seq"] for _ in range(4)]
        assert seqs == [1, 2, 3, 4]
        time.sleep(0.4)
        assert fake_capture["calls"] == 4  # server stopped capturing: nothing in flight budget
        ws.send_json({"type": "ack", "seq": 4})
        assert unpack_frame(ws.receive_bytes())[0]["seq"] == 5


def test_ws_dedup_skips_identical_frames_then_heartbeat(client, fake_capture, monkeypatch):
    monkeypatch.setattr(screen_ws, "HEARTBEAT_FRAME_S", 0.3)
    fake_capture["same"] = True
    with _connect(client) as ws:
        ws.receive_json()
        t0 = time.monotonic()
        m1, p1 = unpack_frame(ws.receive_bytes())
        ws.send_json({"type": "ack", "seq": m1["seq"]})
        m2, p2 = unpack_frame(ws.receive_bytes())  # only the heartbeat re-send
        assert time.monotonic() - t0 >= 0.25
        assert m2["seq"] == 2 and p2 == p1
        assert fake_capture["calls"] > 2  # captured repeatedly but suppressed


def test_ws_config_changes_apply_and_force_frame(client, fake_capture):
    with _connect(client) as ws:
        ws.receive_json()
        ws.receive_bytes()
        ws.send_json({"type": "config", "quality": "low", "format": "webp"})
        while True:
            m = ws.receive()
            if m.get("text"):
                import json

                msg = json.loads(m["text"])
                if msg["type"] == "config_applied":
                    break
        assert (msg["quality"], msg["fps"], msg["scale"], msg["format"]) == ("low", 8, 0.5, "webp")
        assert client.app.state.dudung.active_monitor == 1


def test_ws_invalid_config_is_nonfatal(client, fake_capture):
    with _connect(client) as ws:
        ws.receive_json()
        ws.send_json({"type": "config", "fps": 999})
        seen = None
        for _ in range(20):
            m = ws.receive()
            if m.get("text"):
                import json

                seen = json.loads(m["text"])
                if seen["type"] == "error":
                    break
        assert seen["type"] == "error" and seen["code"] == "invalid_config"


def test_second_screen_connection_replaces_first(client, fake_capture):
    from starlette.websockets import WebSocketDisconnect

    tok = login(client)
    with client.websocket_connect(f"/ws/screen?ticket={ticket(client, tok)}") as a:
        a.receive_json()
        with client.websocket_connect(f"/ws/screen?ticket={ticket(client, tok)}") as b:
            b.receive_json()
            with pytest.raises(WebSocketDisconnect) as e:
                for _ in range(200):
                    a.receive_bytes()  # raises WebSocketDisconnect once the close frame arrives
            assert e.value.code == 4009


def test_snapshot_endpoint(client):
    from tests.conftest import auth

    try:
        capture.grab(1)
    except Exception as e:
        pytest.skip(f"tidak ada layar: {e}")
    r = client.get("/api/screen/snapshot?format=webp&scale=0.25", headers=auth(login(client)))
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert int(r.headers["X-Screen-Width"]) > 0

