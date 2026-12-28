from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from app.mcp.manager import McpManager, convert_result, parse_config
from tests.conftest import FIXTURE_SERVER, auth, login, wait_running, write_mcp_config

# ---- config parsing -----------------------------------------------------------


def test_parse_standard_claude_format():
    cfgs = parse_config({"mcpServers": {
        "fs": {"command": "npx", "args": ["-y", "pkg", 5], "env": {"A": 1}},
        "web": {"url": "https://x/mcp", "headers": {"Authorization": "Bearer t"}},
        "off": {"command": "x", "disabled": True},
    }})
    assert cfgs["fs"].transport == "stdio" and cfgs["fs"].args == ["-y", "pkg", "5"] and cfgs["fs"].env == {"A": "1"}
    assert cfgs["web"].transport == "http" and cfgs["web"].headers["Authorization"] == "Bearer t"
    assert cfgs["off"].disabled is True


@pytest.mark.parametrize("bad", [[], {"mcpServers": []}, {"mcpServers": {"a": {}}}, {"mcpServers": {"a__b": {"command": "x"}}},
                                 {"mcpServers": {"a": "str"}}])
def test_parse_rejects_bad_config(bad):
    with pytest.raises(ValueError):
        parse_config(bad)


def test_convert_result_uses_snake_case_fields():
    class T:  # mimics mcp.types.TextContent
        type, text = "text", "hello"

    class I:
        type, data, mime_type = "image", "AAAA", "image/png"

    class R:
        content, structured_content, is_error = [T(), I()], None, False

    blocks, err = convert_result(R())
    assert blocks == [{"type": "text", "text": "hello"}, {"type": "image", "mime": "image/png", "data_b64": "AAAA"}] and not err

    class S:
        content, structured_content, is_error = [], {"k": 1}, True

    blocks, err = convert_result(S())
    assert blocks == [{"type": "text", "text": '{"k": 1}'}] and err

    class Big(R):
        content = [type("B", (), {"type": "text", "text": "x" * 30000})()]

    assert convert_result(Big())[0][0]["truncated"] is True


async def test_bad_config_file_is_reported_not_fatal(tmp_path):
    (tmp_path / "c.json").write_text("{not json")
    m = McpManager(tmp_path / "c.json", tmp_path / "s.json")
    await m.start()
    assert m.list_servers() == [] and "tidak valid" in m.config_error


async def test_missing_config_is_empty(tmp_path):
    m = McpManager(tmp_path / "nope.json", tmp_path / "s.json")
    await m.start()
    assert m.list_servers() == [] and m.config_error is None


# ---- real subprocess servers ---------------------------------------------------------


async def test_stdio_lifecycle_toggle_and_tree_kill(tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"mcpServers": {"fx": {"command": sys.executable, "args": [FIXTURE_SERVER]},
                                              "bad": {"command": "definitely-not-a-command"}}}))
    m = McpManager(cfg, tmp_path / "s.json", 30)
    await m.start()
    for rt in m.runtimes.values():
        await m._await_ready(rt)
    by = {s["name"]: s for s in m.list_servers()}
    assert by["fx"]["status"] == "running" and by["fx"]["tool_count"] == 5 and by["fx"]["pid"]
    assert by["bad"]["status"] == "error" and by["bad"]["error"]  # failure is data, not an exception

    blocks, err = await m.call_tool("fx", "echo", {"text": "hi"})
    assert blocks == [{"type": "text", "text": "echo:hi"}] and not err
    blocks, err = await m.call_tool("fx", "fail", {"reason": "boom"})
    assert err is True  # result.is_error

    pids = list(m.runtimes["fx"].pids)
    tree = [p for pid in pids for p in psutil.Process(pid).children(recursive=True)] + [psutil.Process(p) for p in pids]
    off = await m.toggle_server("fx", False)
    assert off["status"] == "stopped" and off["enabled"] is False
    assert json.loads((tmp_path / "s.json").read_text())["servers"]["fx"]["enabled"] is False
    time.sleep(0.3)
    assert not any(p.is_running() for p in tree)  # whole tree gone, including grandchildren
    assert json.loads(cfg.read_text())["mcpServers"]["fx"].get("disabled") is None  # user's config untouched

    on = await m.toggle_server("fx", True)
    assert on["status"] == "running"
    killed = await m.kill_all()
    assert killed >= 1 and m.list_servers()[0]["status"] == "stopped"
    await m.stop()


async def test_state_file_survives_restart_and_disables_autostart(tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"mcpServers": {"fx": {"command": sys.executable, "args": [FIXTURE_SERVER]}}}))
    m = McpManager(cfg, tmp_path / "s.json")
    await m.start()
    await m._await_ready(m.runtimes["fx"])
    await m.toggle_server("fx", False)
    m.toggle_tool("fx", "echo", False)
    m2 = McpManager(cfg, tmp_path / "s.json")
    await m2.start()
    assert m2.list_servers()[0]["status"] == "stopped" and m2.server_enabled("fx") is False
    assert m2.tool_enabled("fx", "echo") is False and m2.tool_enabled("fx", "pid") is True


async def test_disabled_flag_in_config_means_not_started(tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"mcpServers": {"fx": {"command": sys.executable, "args": [FIXTURE_SERVER], "disabled": True}}}))
    m = McpManager(cfg, tmp_path / "s.json")
    await m.start()
    assert m.list_servers()[0]["status"] == "stopped" and m.list_servers()[0]["enabled"] is False


async def test_streamable_http_transport(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    proc = subprocess.Popen([sys.executable, FIXTURE_SERVER], env={**os.environ, "FIXTURE_HTTP_PORT": str(port)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        cfg = tmp_path / "c.json"
        cfg.write_text(json.dumps({"mcpServers": {"h": {"url": f"http://127.0.0.1:{port}/mcp"}}}))
        m = McpManager(cfg, tmp_path / "s.json", 30)
        await m.start()
        await m._await_ready(m.runtimes["h"])
        assert m.list_servers()[0]["transport"] == "http" and m.list_servers()[0]["status"] == "running"
        assert (await m.call_tool("h", "echo", {"text": "x"}))[0][0]["text"] == "echo:x"
        await m.stop()
    finally:
        proc.kill()


# ---- REST -----------------------------------------------------------------------------


def test_rest_servers_tools_toggle_reload(mcp_client):
    h = auth(login(mcp_client))
    s = wait_running(mcp_client, login(mcp_client))
    assert s["status"] == "running" and s["transport"] == "stdio" and s["tool_count"] == 5

    tools = mcp_client.get("/api/mcp/servers/fx/tools", headers=h).json()
    by = {t["name"]: t for t in tools["tools"]}
    assert by["read_note"]["full_name"] == "fx__read_note" and by["read_note"]["risk"] == "low"
    assert by["run_command"]["risk"] == "high" and by["echo"]["risk"] == "high"  # unknown -> fail-closed
    assert by["echo"]["input_schema"]["properties"]["text"]  # snake_case input_schema passed through

    r = mcp_client.post("/api/mcp/servers/fx/tools/echo/toggle", headers=h, json={"enabled": False})
    assert r.json() == {"server": "fx", "tool": "echo", "enabled": False}
    st = mcp_client.app.state.dudung
    assert "fx__echo" not in [f"{s}__{t.name}" for s, t in st.mcp.active_tools()]
    assert mcp_client.post("/api/mcp/servers/fx/tools/nope/toggle", headers=h, json={"enabled": True}).status_code == 404
    assert mcp_client.post("/api/mcp/servers/zzz/toggle", headers=h, json={"enabled": True}).status_code == 404
    assert mcp_client.get("/api/mcp/servers/zzz/tools", headers=h).status_code == 404
    assert mcp_client.post("/api/mcp/servers/fx/toggle", headers=h, json={}).status_code == 422

    off = mcp_client.post("/api/mcp/servers/fx/toggle", headers=h, json={"enabled": False}).json()
    assert off["status"] == "stopped" and off["enabled"] is False
    on = mcp_client.post("/api/mcp/servers/fx/toggle", headers=h, json={"enabled": True}).json()
    assert on["status"] == "running"

    rl = mcp_client.post("/api/mcp/reload", headers=h)
    assert rl.status_code == 200 and rl.json()["servers"][0]["name"] == "fx"
    assert wait_running(mcp_client, login(mcp_client))["status"] == "running"
    assert mcp_client.get("/api/mcp/servers").status_code == 401


def test_rest_failed_server_is_200_with_error(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    write_mcp_config(settings, {"bad": {"command": "definitely-not-a-command"}})
    with TestClient(create_app(settings)) as c:
        tok = login(c)
        s = wait_running(c, tok, "bad")
        assert s["status"] == "error" and s["error"]
        r = c.post("/api/mcp/servers/bad/toggle", headers=auth(tok), json={"enabled": True})
        assert r.status_code == 200 and r.json()["status"] == "error"


def test_server_name_with_double_underscore_rejected(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    write_mcp_config(settings, {"a__b": {"command": "x"}})
    with TestClient(create_app(settings)) as c:
        body = c.get("/api/mcp/servers", headers=auth(login(c))).json()
        assert body["servers"] == [] and "__" in body["config_error"]


def test_no_leftover_fixture_processes_after_shutdown(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    write_mcp_config(settings)
    with TestClient(create_app(settings)) as c:
        tok = login(c)
        wait_running(c, tok)
        pids = c.app.state.dudung.mcp.runtimes["fx"].pids
        assert pids and all(psutil.pid_exists(p) for p in pids)
    time.sleep(0.5)
    assert not any(psutil.pid_exists(p) for p in pids)
    assert Path(settings.data_dir).exists()
