from __future__ import annotations

import asyncio
import time

import pytest

from app.system import monitor, windows
from app.system.hotkey import COMBO, KillHotkey
from tests.conftest import auth, login


class FakeVolume:
    def __init__(self, level=0.5, muted=False) -> None:
        self.level, self.muted = level, muted

    def get(self):
        return self.level, self.muted

    def set_level(self, level): self.level = level
    def set_muted(self, muted): self.muted = muted


@pytest.fixture
def sysclient(client):
    st = client.app.state.dudung
    st.volume = FakeVolume()
    st.lock_calls = 0

    def fake_lock():
        st.lock_calls += 1
        return True

    st.lock_screen = fake_lock
    return client, st, login(client)


# ---- monitor -------------------------------------------------------------------


def test_stats_shape(sysclient):
    c, _, tok = sysclient
    r = c.get("/api/system/stats", headers=auth(tok))
    assert r.status_code == 200
    d = r.json()
    assert d["at"].endswith("Z") and d["hostname"]
    assert 0 <= d["cpu"]["percent"] <= 100 and d["cpu"]["cores"] >= 1
    assert d["memory"]["total_mb"] > d["memory"]["used_mb"] > 0
    assert d["disk"] and {"mount", "total_gb", "used_gb", "percent"} <= set(d["disk"][0])
    assert set(d["battery"]) == {"present", "percent", "plugged", "secs_left"}
    n = d["network"]
    assert n["up_kbps"] >= 0 and n["down_kbps"] >= 0 and isinstance(n["interfaces"], list)


def test_desktop_battery_has_null_fields(monkeypatch):
    monkeypatch.setattr(monitor.psutil, "sensors_battery", lambda: None)
    assert monitor._battery() == {"present": False, "percent": None, "plugged": None, "secs_left": None}


def test_battery_unlimited_secsleft_is_null(monkeypatch):
    class B:
        percent, power_plugged, secsleft = 81.6, True, -2  # psutil POWER_TIME_UNLIMITED

    monkeypatch.setattr(monitor.psutil, "sensors_battery", lambda: B())
    assert monitor._battery() == {"present": True, "percent": 82, "plugged": True, "secs_left": None}


def test_network_rate_uses_previous_sample(monkeypatch):
    monkeypatch.setattr(monitor, "_net_prev", None)

    class IO:
        def __init__(self, s, r): self.bytes_sent, self.bytes_recv = s, r

    seq = iter([IO(1000, 1000), IO(1000 + 125_000, 1000 + 250_000)])
    clock = iter([10.0, 11.0])
    monkeypatch.setattr(monitor.psutil, "net_io_counters", lambda: next(seq))
    monkeypatch.setattr(monitor.time, "monotonic", lambda: next(clock))
    assert monitor._network()["up_kbps"] == 0  # first sample has no baseline
    n = monitor._network()
    assert n["up_kbps"] == 1000.0 and n["down_kbps"] == 2000.0  # 125 kB/s = 1000 kbit/s


def test_processes_limit_and_order(sysclient):
    c, _, tok = sysclient
    monitor.processes(5)  # prime cpu counters
    r = c.get("/api/system/processes?limit=5", headers=auth(tok))
    assert r.status_code == 200
    items = r.json()["items"]
    assert 1 <= len(items) <= 5
    assert all({"pid", "name", "cpu_percent", "memory_mb"} == set(i) for i in items)
    keys = [(i["cpu_percent"], i["memory_mb"]) for i in items]
    assert keys == sorted(keys, reverse=True)
    assert all(i["pid"] != 0 for i in items)


@pytest.mark.parametrize("limit", ["0", "101", "abc"])
def test_processes_bad_limit(sysclient, limit):
    c, _, tok = sysclient
    assert c.get(f"/api/system/processes?limit={limit}", headers=auth(tok)).status_code == 422


def test_system_requires_auth(client):
    for path in ("stats", "processes", "volume"):
        assert client.get(f"/api/system/{path}").status_code == 401
    assert client.post("/api/system/lock").status_code == 401


# ---- volume --------------------------------------------------------------------


def test_volume_get_and_set(sysclient):
    c, st, tok = sysclient
    h = auth(tok)
    assert c.get("/api/system/volume", headers=h).json() == {"level": 0.5, "muted": False}
    assert c.post("/api/system/volume", headers=h, json={"level": 0.8}).json() == {"level": 0.8, "muted": False}
    assert c.post("/api/system/volume", headers=h, json={"muted": True}).json() == {"level": 0.8, "muted": True}
    assert st.volume.muted is True


def test_volume_delta_is_clamped(sysclient):
    c, st, tok = sysclient
    h = auth(tok)
    assert c.post("/api/system/volume", headers=h, json={"delta": -0.1}).json()["level"] == 0.4
    assert c.post("/api/system/volume", headers=h, json={"delta": 1}).json()["level"] == 1.0
    assert c.post("/api/system/volume", headers=h, json={"delta": -1}).json()["level"] == 0.0


@pytest.mark.parametrize(
    "body",
    [{}, {"level": 0.5, "muted": True}, {"level": 0.2, "delta": 0.1}, {"level": 1.5}, {"level": -0.1}, {"delta": 2}, {"muted": "x"}],
)
def test_volume_rejects_bad_body(sysclient, body):
    c, st, tok = sysclient
    assert c.post("/api/system/volume", headers=auth(tok), json=body).status_code == 422
    assert st.volume.level == 0.5  # nothing was applied


def test_volume_change_is_audited(sysclient):
    c, _, tok = sysclient
    c.post("/api/system/volume", headers=auth(tok), json={"level": 0.3})
    assert any(e["type"] == "volume" for e in c.get("/api/audit", headers=auth(tok)).json()["items"])


def test_volume_without_audio_device_is_503(sysclient):
    c, st, tok = sysclient

    class Broken:
        def get(self): raise windows.SystemUnavailable("tidak ada perangkat")

    st.volume = Broken()
    r = c.get("/api/system/volume", headers=auth(tok))
    assert r.status_code == 503 and r.json()["error"]["code"] == "system_unavailable"


# ---- lock ----------------------------------------------------------------------


def test_lock_calls_workstation_lock(sysclient):
    c, st, tok = sysclient
    assert c.post("/api/system/lock", headers=auth(tok)).json() == {"ok": True}
    assert st.lock_calls == 1


def test_lock_failure_reports_error(sysclient):
    c, st, tok = sysclient
    st.lock_screen = lambda: False
    assert c.post("/api/system/lock", headers=auth(tok)).status_code == 500


# ---- kill switch: optional screen lock ------------------------------------------


def test_kill_switch_lock_screen_optional(sysclient):
    c, st, tok = sysclient
    r = c.post("/api/kill-switch", headers=auth(tok), json={"reason": "uji"})
    assert r.status_code == 200 and st.lock_calls == 0
    new = login(c)
    c.post("/api/kill-switch/unlock", headers=auth(new), json={"pin": "246810"})
    new = login(c)
    r = c.post("/api/kill-switch", headers=auth(new), json={"lock_screen": True})
    assert r.status_code == 200 and st.lock_calls == 1


def test_kill_switch_survives_lock_screen_failure(sysclient):
    c, st, tok = sysclient

    def boom():
        raise OSError("no session")

    st.lock_screen = boom
    r = c.post("/api/kill-switch", headers=auth(tok), json={"lock_screen": True})
    assert r.status_code == 200 and r.json()["locked"] is True and st.locked


def test_kill_switch_blocks_system_endpoints(sysclient):
    c, st, tok = sysclient
    c.post("/api/kill-switch", headers=auth(tok))
    new = login(c)
    for method, path in (("get", "/api/system/stats"), ("post", "/api/system/lock")):
        r = getattr(c, method)(path, headers=auth(new))
        assert r.status_code == 403 and r.json()["error"]["code"] == "kill_switch_active"


def test_kill_switch_audit_records_reason_and_unlock(sysclient):
    c, st, tok = sysclient
    c.post("/api/kill-switch", headers=auth(tok), json={"reason": "uji audit"})
    new = login(c)
    c.post("/api/kill-switch/unlock", headers=auth(new), json={"pin": "246810"})
    events = c.get("/api/audit?limit=20", headers=auth(new)).json()["items"]
    kill = next(e for e in events if e["type"] == "kill_switch")
    assert kill["reason"] == "uji audit" and kill["source"] == "api"
    assert any(e["type"] == "unlock" for e in events)


# ---- hotkey --------------------------------------------------------------------


class FakeListener:
    def __init__(self, combo, on_fire) -> None:
        self.combo, self.on_fire, self.started, self.stopped = combo, on_fire, False, False

    def start(self): self.started = True
    def stop(self): self.stopped = True


def test_hotkey_fire_runs_action_on_loop():
    async def main():
        hits = []

        async def action():
            hits.append(asyncio.get_running_loop())

        made = []

        def factory(combo, cb):
            made.append(FakeListener(combo, cb))
            return made[-1]

        hk = KillHotkey(action, asyncio.get_running_loop(), factory)
        assert hk.start() is True
        assert made[0].combo == COMBO == "<ctrl>+<alt>+<shift>+k" and made[0].started
        await asyncio.to_thread(made[0].on_fire)  # like pynput: from another thread
        for _ in range(50):
            if hits:
                break
            await asyncio.sleep(0.02)
        assert hits and hits[0] is asyncio.get_running_loop()
        hk.stop()
        assert made[0].stopped

    asyncio.run(main())


def test_hotkey_start_failure_is_not_fatal():
    def factory(combo, cb):
        raise RuntimeError("no display")

    async def main():
        async def action(): ...

        assert KillHotkey(action, asyncio.get_running_loop(), factory).start() is False

    asyncio.run(main())


def test_hotkey_disabled_by_default(client):
    assert client.app.state.dudung.hotkey is None


def test_hotkey_enabled_engages_kill_switch(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    made = []

    def factory(combo, cb):
        made.append(FakeListener(combo, cb))
        return made[-1]

    settings.kill_hotkey = True
    app = create_app(settings)
    app.state.dudung.hotkey_factory = factory
    with TestClient(app) as c:
        st = app.state.dudung
        assert st.hotkey is not None and made and made[0].started
        tok = login(c)
        made[0].on_fire()  # the physical key press
        end = time.time() + 5
        while not st.locked and time.time() < end:
            time.sleep(0.02)
        assert st.locked
        assert c.get("/api/system/stats", headers=auth(tok)).status_code in (401, 403)
        assert any(e["source"] == "hotkey" for e in st.audit.tail(10) if e["type"] == "kill_switch")
    assert made[0].stopped
