from __future__ import annotations

import pytest

from app.control.events import ControlError, RateLimiter
from tests.conftest import FakeClipboard, FakeDriver, login, make_dispatcher, ticket


async def run(d, **ev):
    return await d.handle(ev)


# ---- mouse -----------------------------------------------------------------
async def test_mouse_move_is_coalesced_with_remainder():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    for _ in range(5):
        await run(d, type="mouse_move", dx=0.4, dy=-0.4)  # sums to 2.0 / -2.0
    assert drv.calls == []  # nothing until the flusher runs
    d.flush_moves()
    assert drv.calls == [("move_rel", 2, -2)]
    await run(d, type="mouse_move", dx=0.6, dy=0)
    d.flush_moves()
    assert drv.calls[-1] != ("move_rel", 0, 0) and len(drv.calls) == 1  # 0.6 carried, not lost
    await run(d, type="mouse_move", dx=0.6, dy=0)
    d.flush_moves()
    assert drv.calls[-1] == ("move_rel", 1, 0)


async def test_pending_motion_applied_before_next_event():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    await run(d, type="mouse_move", dx=10, dy=5)
    await run(d, type="mouse_click", button="left")
    assert drv.calls == [("move_rel", 10, 5), ("click", "left", 1)]


async def test_mouse_abs_normalized_and_monitor_offset():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    await run(d, type="mouse_abs", x=0.0, y=0.0)
    await run(d, type="mouse_abs", x=1.0, y=1.0)
    await run(d, type="mouse_abs", x=0.5, y=0.5, monitor=2)
    assert drv.calls == [("move_abs", 0, 0), ("move_abs", 1919, 1079), ("move_abs", 1920 + 500, 250)]


async def test_active_monitor_is_used_by_default():
    drv = FakeDriver()
    d = make_dispatcher(drv, active=2)
    await run(d, type="mouse_abs", x=0, y=0)
    assert drv.calls == [("move_abs", 1920, 0)]


async def test_tap_click_down_up():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    assert await run(d, id="t1", type="mouse_tap", x=0.5, y=0.5, count=2, button="right") == "t1"
    await run(d, type="mouse_click", button="middle")
    await run(d, type="mouse_down")
    await run(d, type="mouse_up")
    assert drv.calls[1:] == [("click", "right", 2), ("click", "middle", 1), ("press", "left"), ("release", "left")]


async def test_scroll_accumulates_fractions():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    await run(d, type="scroll", dy=0.6)
    assert drv.calls == []
    await run(d, type="scroll", dy=0.6)
    assert drv.calls == [("scroll", 0, 1)]
    await run(d, type="scroll", dy=-2.5, dx=1.0)
    assert drv.calls[-1] == ("scroll", 1, -2)


# ---- keyboard --------------------------------------------------------------
async def test_keys_and_aliases():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    await run(d, type="key", key="Enter")
    await run(d, type="key", key="ESCAPE")
    await run(d, type="key", key="a", action="down")
    await run(d, type="key", key="F12")
    assert drv.calls == [("key", "enter", "press"), ("key", "esc", "press"), ("key", "a", "down"), ("key", "f12", "press")]


async def test_hotkeys():
    drv = FakeDriver()
    d = make_dispatcher(drv)
    for keys in (["ctrl", "c"], ["Ctrl", "V"], ["alt", "tab"], ["win"], ["ctrl", "shift", "esc"]):
        await run(d, type="hotkey", keys=keys)
    assert [c[1] for c in drv.calls] == [("ctrl", "c"), ("ctrl", "v"), ("alt", "tab"), ("win",), ("ctrl", "shift", "esc")]


@pytest.mark.parametrize("ev,code", [
    ({"type": "key", "key": "banana"}, "unsupported_key"),
    ({"type": "hotkey", "keys": ["ctrl", "alt", "delete"]}, "unsupported_key"),
    ({"type": "hotkey", "keys": ["ctrl", "??"]}, "unsupported_key"),
    ({"type": "nope"}, "invalid_event"),
    ({"type": "mouse_abs", "x": 1.5, "y": 0}, "invalid_event"),
    ({"type": "mouse_move", "dx": "a", "dy": 0}, "invalid_event"),
    ({"type": "mouse_move", "dx": float("nan"), "dy": 0}, "invalid_event"),
    ({"type": "mouse_click", "button": "side"}, "invalid_event"),
    ({"type": "hotkey", "keys": []}, "invalid_event"),
    ({"type": "text", "text": ""}, "invalid_event"),
    ({"type": "text", "text": "x" * 2001}, "invalid_event"),
    ({"type": "scroll"}, "invalid_event"),
])
async def test_invalid_events_rejected(ev, code):
    d = make_dispatcher()
    with pytest.raises(ControlError) as e:
        await d.handle({"id": "z", **ev})
    assert e.value.code == code and e.value.id == "z"


async def test_driver_oserror_maps_to_secure_desktop():
    drv = FakeDriver()
    drv.fail_hotkey = True
    d = make_dispatcher(drv)
    with pytest.raises(ControlError) as e:
        await run(d, id="q", type="hotkey", keys=["ctrl", "c"])
    assert e.value.code == "secure_desktop" and e.value.id == "q"


# ---- text + clipboard backup/restore --------------------------------------
async def test_short_text_types_directly_without_clipboard():
    drv, clip = FakeDriver(), FakeClipboard()
    d = make_dispatcher(drv, clip)
    await run(d, type="text", text="halo dunia \u00e9")
    assert drv.calls == [("type", "halo dunia \u00e9")] and clip.log == []


async def test_long_text_uses_paste_and_restores_clipboard():
    drv, clip = FakeDriver(), FakeClipboard("rahasia lama")
    d = make_dispatcher(drv, clip)
    long = "kalimat panjang " * 20
    await run(d, type="text", text=long)
    assert clip.log == ["snapshot", ("set", long), ("restore", "rahasia lama")]
    assert drv.calls == [("hotkey", ("ctrl", "v"))]
    assert clip.content == "rahasia lama"


async def test_empty_clipboard_is_restored_to_empty():
    clip = FakeClipboard(None)
    d = make_dispatcher(FakeDriver(), clip)
    await run(d, type="text", text="y" * 100)
    assert clip.log[-1] == ("restore", None) and clip.content is None


async def test_clipboard_restored_even_when_paste_fails():
    drv, clip = FakeDriver(), FakeClipboard("keep me")
    drv.fail_hotkey = True
    d = make_dispatcher(drv, clip)
    with pytest.raises(ControlError):
        await run(d, type="text", text="z" * 100)
    assert clip.content == "keep me"


async def test_non_text_clipboard_is_left_untouched():
    drv, clip = FakeDriver(), FakeClipboard(restorable=False)
    d = make_dispatcher(drv, clip)
    await run(d, type="text", text="w" * 100)
    assert clip.log == ["snapshot"]  # never set/restored
    assert drv.calls == [("type", "w" * 100)]


async def test_concurrent_text_events_do_not_interleave_clipboard_ops():
    import asyncio

    clip = FakeClipboard("orig")
    d = make_dispatcher(FakeDriver(), clip)
    await asyncio.gather(*(run(d, type="text", text=c * 100) for c in "abc"))
    ops = [o if isinstance(o, str) else o[0] for o in clip.log]
    assert ops == ["snapshot", "set", "restore"] * 3
    assert clip.content == "orig"


# ---- rate limiter ----------------------------------------------------------
def test_rate_limiter_sliding_window():
    now = [0.0]
    rl = RateLimiter(3, 1.0, clock=lambda: now[0])
    assert [rl.allow() for _ in range(4)] == [True, True, True, False]
    now[0] = 1.1
    assert rl.allow() is True


# ---- WebSocket integration -------------------------------------------------
def _ws(client):
    return client.websocket_connect(f"/ws/control?ticket={ticket(client, login(client))}")


def test_ws_hello_ack_and_errors(client):
    with _ws(client) as ws:
        hello = ws.receive_json()
        assert hello == {"type": "hello", "screen": {"width": 1920, "height": 1080}, "max_rate_hz": 120}
        ws.send_json({"id": "a1", "type": "hotkey", "keys": ["alt", "tab"]})
        assert ws.receive_json() == {"type": "ack", "id": "a1"}
        ws.send_json({"id": "a2", "type": "key", "key": "nonsense"})
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "unsupported_key" and err["id"] == "a2"
        ws.send_text("not json")
        assert ws.receive_json()["code"] == "invalid_event"
        ws.send_json({"type": "mouse_move", "dx": 5, "dy": 5})
        ws.send_json({"id": "a3", "type": "mouse_tap", "x": 0.5, "y": 0.5})
        assert ws.receive_json() == {"type": "ack", "id": "a3"}
    calls = client.app.state.dudung.driver.calls
    assert ("hotkey", ("alt", "tab")) in calls
    assert ("move_rel", 5, 5) in calls  # flushed before the tap
    assert calls.index(("move_rel", 5, 5)) < calls.index(("click", "left", 1))


def test_ws_rate_limit_error_then_close(client):
    from starlette.websockets import WebSocketDisconnect

    with _ws(client) as ws:
        ws.receive_json()
        for _ in range(60 + 31 + 5):
            ws.send_json({"type": "mouse_click"})
        codes = []
        with pytest.raises(WebSocketDisconnect) as e:
            while True:
                m = ws.receive_json()
                if m["type"] == "error":
                    codes.append(m["code"])
        assert "rate_limited" in codes and e.value.code == 4429
