from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.control.events import Dispatcher
from app.main import create_app
from app.screen.capture import Monitor

PIN = "246810"


class FakeDriver:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.fail_hotkey = False

    def move_rel(self, dx, dy): self.calls.append(("move_rel", dx, dy))
    def move_abs(self, x, y): self.calls.append(("move_abs", x, y))
    def click(self, button, count=1): self.calls.append(("click", button, count))
    def press(self, button): self.calls.append(("press", button))
    def release(self, button): self.calls.append(("release", button))
    def scroll(self, dx, dy): self.calls.append(("scroll", dx, dy))
    def key(self, key, action="press"): self.calls.append(("key", key, action))

    def hotkey(self, keys):
        if self.fail_hotkey:
            raise OSError("boom")
        self.calls.append(("hotkey", tuple(keys)))

    def type_text(self, text): self.calls.append(("type", text))


class FakeClipboard:
    def __init__(self, content="orig", restorable=True) -> None:
        self.content, self.restorable, self.log = content, restorable, []

    def snapshot(self):
        from app.control.clipboard import Snapshot

        self.log.append("snapshot")
        return Snapshot(self.content) if self.restorable else None

    def set_text(self, text):
        self.log.append(("set", text))
        self.content = text

    def restore(self, snap):
        self.log.append(("restore", snap.text))
        self.content = snap.text


MONITORS = [Monitor(1, 0, 0, 1920, 1080, True), Monitor(2, 1920, 0, 1000, 500)]


def make_dispatcher(driver=None, clip=None, active=1) -> Dispatcher:
    return Dispatcher(driver or FakeDriver(), clip, lambda: MONITORS, lambda: active, paste_delay=0)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        dudung_pin=PIN,
        jwt_secret="test-secret-key-at-least-32-characters-long",
        data_dir=str(tmp_path),
        mcp_config_path=str(tmp_path / "mcp_config.json"),
        approval_timeout_s=5,
        login_max_failures=3,
        login_lockout_seconds=60,
    )


@pytest.fixture
def client(settings):
    app = create_app(settings)
    app.state.dudung.driver = FakeDriver()
    app.state.dudung.dispatcher_factory = lambda st: make_dispatcher(st.driver, None, st.active_monitor)
    with TestClient(app) as c:
        yield c


def login(client: TestClient, pin: str = PIN) -> str:
    r = client.post("/api/auth/login", json={"pin": pin})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def ticket(client: TestClient, token: str) -> str:
    r = client.post("/api/auth/ws-ticket", headers=auth(token))
    assert r.status_code == 200
    return r.json()["ticket"]


# ---- Phase 2 helpers ---------------------------------------------------------
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

from app.ai.base import Provider, TurnOutput  # noqa: E402

FIXTURE_SERVER = str(Path(__file__).parent / "fixtures" / "echo_server.py")


class FakeProvider(Provider):
    """Scripted provider: each generate() pops the next TurnOutput and records what it was given."""

    id = "gemini"
    models = ["gemini-helium"]
    default_model = "gemini-helium"

    def __init__(self, script) -> None:
        self.script = list(script)
        self.calls: list[dict] = []

    @property
    def configured(self) -> bool:
        return True

    async def generate(self, ctx, inp, tools, model, system):
        import copy

        self.calls.append({"inp": copy.deepcopy(inp), "tools": [t.name for t in tools], "model": model, "ctx": dict(ctx)})
        ctx["n"] = ctx.get("n", 0) + 1
        return self.script.pop(0)


def write_mcp_config(settings, servers: dict | None = None) -> None:
    servers = servers if servers is not None else {"fx": {"command": sys.executable, "args": [FIXTURE_SERVER]}}
    Path(settings.mcp_config_path).write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


def wait_running(client: TestClient, token: str, name: str = "fx", timeout: float = 30.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        for s in client.get("/api/mcp/servers", headers=auth(token)).json()["servers"]:
            if s["name"] == name and s["status"] in ("running", "error"):
                return s
        time.sleep(0.1)
    raise AssertionError("server MCP tidak siap")


@pytest.fixture
def mcp_client(settings):
    write_mcp_config(settings)
    app = create_app(settings)
    with TestClient(app) as c:
        yield c