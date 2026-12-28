"""MCP client host: runs every configured server as a long-lived task (contract section 7)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

log = logging.getLogger("dudung.mcp")

SEP = "__"
MAX_TEXT = 20_000


class McpError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class ToolInfo:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ServerCfg:
    name: str
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    disabled: bool = False

    @property
    def transport(self) -> str:
        return "http" if self.url else "stdio"


def parse_config(data: Any) -> dict[str, ServerCfg]:
    """Standard Claude Desktop / Antigravity format: {"mcpServers": {name: {...}}}."""
    if not isinstance(data, dict):
        raise ValueError("mcp_config.json harus objek JSON")
    servers = data.get("mcpServers", data.get("servers", {}))
    if not isinstance(servers, dict):
        raise ValueError("'mcpServers' harus objek")
    out: dict[str, ServerCfg] = {}
    for name, raw in servers.items():
        if not isinstance(raw, dict):
            raise ValueError(f"server {name!r}: konfigurasi harus objek")
        if SEP in name:
            raise ValueError(f"server {name!r}: nama tidak boleh memuat '__'")
        url = raw.get("url") or raw.get("serverUrl")
        cmd = raw.get("command")
        if not url and not cmd:
            raise ValueError(f"server {name!r}: butuh 'command' atau 'url'")
        out[name] = ServerCfg(
            name=name, command=cmd, args=[str(a) for a in raw.get("args", [])],
            env={str(k): str(v) for k, v in (raw.get("env") or {}).items()},
            cwd=raw.get("cwd"), url=url,
            headers={str(k): str(v) for k, v in (raw.get("headers") or {}).items()},
            disabled=bool(raw.get("disabled", False)),
        )
    return out


def convert_result(result: Any) -> tuple[list[dict[str, Any]], bool]:
    """CallToolResult -> (content blocks per contract 5.3, is_error)."""
    blocks: list[dict[str, Any]] = []
    for c in getattr(result, "content", None) or []:
        t = getattr(c, "type", None)
        if t == "text":
            text = c.text
            b: dict[str, Any] = {"type": "text", "text": text[:MAX_TEXT]}
            if len(text) > MAX_TEXT:
                b["truncated"] = True
            blocks.append(b)
        elif t == "image":
            blocks.append({"type": "image", "mime": c.mime_type, "data_b64": c.data})
        elif t == "resource" and getattr(c.resource, "text", None) is not None:
            blocks.append({"type": "text", "text": c.resource.text[:MAX_TEXT]})
        else:
            blocks.append({"type": "text", "text": f"[{t or 'konten'} tidak didukung]"})
    sc = getattr(result, "structured_content", None)
    if sc is not None and not any(b["type"] == "text" for b in blocks):
        blocks.append({"type": "text", "text": json.dumps(sc, ensure_ascii=False)[:MAX_TEXT]})
    return blocks, bool(getattr(result, "is_error", False))


class Runtime:
    """One MCP server connection, owned by a single asyncio task (anyio scopes need that)."""

    def __init__(self, cfg: ServerCfg) -> None:
        self.cfg = cfg
        self.status = "stopped"  # stopped | starting | running | error
        self.error: str | None = None
        self.tools: list[ToolInfo] = []
        self.pids: list[int] = []
        self.started_at: str | None = None
        self.session: Any = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._settled = asyncio.Event()  # set once running or failed

    @property
    def pid(self) -> int | None:
        return self.pids[0] if self.pids else None

    def public(self, enabled: bool) -> dict[str, Any]:
        return {
            "name": self.cfg.name, "enabled": enabled, "status": self.status,
            "transport": self.cfg.transport, "pid": self.pid, "tool_count": len(self.tools),
            "error": self.error, "started_at": self.started_at,
        }


class McpManager:
    def __init__(self, config_path: Path, state_path: Path, start_timeout: float = 30.0) -> None:
        self.config_path, self.state_path, self.start_timeout = config_path, state_path, start_timeout
        self.cfgs: dict[str, ServerCfg] = {}
        self.runtimes: dict[str, Runtime] = {}
        self.state: dict[str, Any] = {"servers": {}, "tools": {}}
        self.config_error: str | None = None
        self._spawn_lock = asyncio.Lock()
        self._load_state()

    # ---- persistence -------------------------------------------------------
    def _load_state(self) -> None:
        try:
            d = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.state = {"servers": dict(d.get("servers", {})), "tools": dict(d.get("tools", {}))}
        except (OSError, ValueError):
            pass

    def _save_state(self) -> None:
        try:
            self.state_path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        except OSError:
            log.warning("Gagal menyimpan mcp_state.json")

    def load_config(self) -> None:
        try:
            self.cfgs = parse_config(json.loads(self.config_path.read_text(encoding="utf-8")))
            self.config_error = None
        except FileNotFoundError:
            self.cfgs, self.config_error = {}, None
        except (OSError, ValueError) as e:
            self.cfgs, self.config_error = {}, f"mcp_config.json tidak valid: {e}"
            log.error(self.config_error)

    # ---- enable flags --------------------------------------------------------
    def server_enabled(self, name: str) -> bool:
        cfg = self.cfgs.get(name)
        if cfg is None:
            return False
        return bool(self.state["servers"].get(name, {}).get("enabled", not cfg.disabled))

    def tool_enabled(self, server: str, tool: str) -> bool:
        return bool(self.state["tools"].get(server, {}).get(tool, True))

    # ---- lifecycle -----------------------------------------------------------
    async def start(self) -> None:
        """Load config and launch enabled servers in the background (never blocks app startup)."""
        self.load_config()
        for name, cfg in self.cfgs.items():
            self.runtimes.setdefault(name, Runtime(cfg)).cfg = cfg
            if self.server_enabled(name):
                self._launch(name)

    def _launch(self, name: str) -> Runtime:
        rt = self.runtimes[name]
        if rt._task and not rt._task.done():
            return rt
        rt._stop, rt._settled = asyncio.Event(), asyncio.Event()
        rt.status, rt.error, rt.tools, rt.pids = "starting", None, [], []
        rt._task = asyncio.create_task(self._run(rt), name=f"mcp:{name}")
        return rt

    async def _run(self, rt: Runtime) -> None:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        cfg = rt.cfg
        try:
            if cfg.url:
                http = create_mcp_http_client(headers=cfg.headers or None)
                transport = streamable_http_client(cfg.url, http_client=http)
            else:
                env = {**os.environ, **cfg.env}
                params = StdioServerParameters(command=cfg.command, args=cfg.args, env=env, cwd=cfg.cwd)
                transport = stdio_client(params)
            async with self._spawn_lock:  # serialize so the child-pid diff is unambiguous
                before = {p.pid for p in psutil.Process().children()}
                cm = await transport.__aenter__()
                rt.pids = [p.pid for p in psutil.Process().children() if p.pid not in before]
            try:
                read, write = cm[0], cm[1]
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    rt.tools = [
                        ToolInfo(t.name, t.description or "", dict(t.input_schema or {"type": "object"}))
                        for t in listed.tools
                    ]
                    rt.session = session
                    rt.status, rt.error = "running", None
                    rt.started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    rt._settled.set()
                    await rt._stop.wait()
            finally:
                rt.session = None
                await transport.__aexit__(None, None, None)
        except asyncio.CancelledError:
            raise
        except BaseException as e:  # incl. ExceptionGroup from anyio task groups
            rt.status, rt.error = "error", _describe(e)
            log.warning("MCP %s gagal: %s", cfg.name, rt.error)
        finally:
            if rt.status != "error":
                rt.status = "stopped"
            rt.session = None
            rt._settled.set()

    async def _await_ready(self, rt: Runtime) -> None:
        try:
            await asyncio.wait_for(rt._settled.wait(), self.start_timeout)
        except asyncio.TimeoutError:
            pass  # still 'starting'; caller reports current status

    async def stop_server(self, name: str) -> int:
        rt = self.runtimes.get(name)
        if rt is None:
            return 0
        killed = self._kill_tree(rt)  # make sure child trees die even if graceful exit hangs
        rt._stop.set()
        if rt._task and not rt._task.done():
            try:
                await asyncio.wait_for(asyncio.shield(rt._task), 5)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                rt._task.cancel()
                await asyncio.gather(rt._task, return_exceptions=True)
        if rt.status != "error":
            rt.status = "stopped"
        rt.tools, rt.pids, rt.session = [], [], None
        return killed

    @staticmethod
    def _kill_tree(rt: Runtime) -> int:
        n = 0
        for pid in list(rt.pids):
            try:
                proc = psutil.Process(pid)
                victims = proc.children(recursive=True) + [proc]
            except psutil.NoSuchProcess:
                continue
            for p in victims:
                try:
                    p.kill()
                    n += 1
                except psutil.NoSuchProcess:
                    pass
        return n

    async def stop(self) -> None:
        await asyncio.gather(*(self.stop_server(n) for n in list(self.runtimes)), return_exceptions=True)

    async def kill_all(self) -> int:
        """Kill-switch hook: hard-kill every MCP child process tree right now."""
        killed = sum(self._kill_tree(rt) for rt in self.runtimes.values())
        for rt in self.runtimes.values():
            rt._stop.set()
            if rt._task and not rt._task.done():
                rt._task.cancel()
        await asyncio.gather(*(rt._task for rt in self.runtimes.values() if rt._task), return_exceptions=True)
        for rt in self.runtimes.values():
            rt.status, rt.tools, rt.pids, rt.session = "stopped", [], [], None
        return killed

    async def reload(self) -> None:
        await self.stop()
        self.runtimes.clear()
        await self.start()

    # ---- REST helpers --------------------------------------------------------
    def list_servers(self) -> list[dict[str, Any]]:
        return [self.runtimes[n].public(self.server_enabled(n)) for n in self.cfgs if n in self.runtimes]

    def _rt(self, name: str) -> Runtime:
        rt = self.runtimes.get(name)
        if rt is None:
            raise McpError(404, "not_found", f"Server MCP '{name}' tidak ada.")
        return rt

    async def toggle_server(self, name: str, enabled: bool) -> dict[str, Any]:
        rt = self._rt(name)
        self.state["servers"].setdefault(name, {})["enabled"] = enabled
        self._save_state()
        if enabled:
            self._launch(name)
            await self._await_ready(rt)
        else:
            await self.stop_server(name)
        return rt.public(enabled)

    def list_tools(self, name: str, policy=None) -> dict[str, Any]:
        rt = self._rt(name)
        items = []
        for t in rt.tools:
            risk = policy.classify(name, t.name, None)[0] if policy else None
            items.append({
                "name": t.name, "full_name": f"{name}{SEP}{t.name}", "description": t.description,
                "enabled": self.tool_enabled(name, t.name), "risk": risk, "input_schema": t.input_schema,
            })
        return {"server": name, "tools": items}

    def toggle_tool(self, server: str, tool: str, enabled: bool) -> dict[str, Any]:
        rt = self._rt(server)
        if rt.tools and tool not in {t.name for t in rt.tools}:
            raise McpError(404, "not_found", f"Tool '{tool}' tidak ada di server '{server}'.")
        self.state["tools"].setdefault(server, {})[tool] = enabled
        self._save_state()
        return {"server": server, "tool": tool, "enabled": enabled}

    # ---- orchestrator API -----------------------------------------------------
    def active_tools(self, only_servers: list[str] | None = None) -> list[tuple[str, ToolInfo]]:
        out = []
        for name, rt in self.runtimes.items():
            if rt.status != "running" or not self.server_enabled(name):
                continue
            if only_servers is not None and name not in only_servers:
                continue
            out += [(name, t) for t in rt.tools if self.tool_enabled(name, t.name)]
        return out

    async def call_tool(self, server: str, tool: str, arguments: dict[str, Any], timeout: float = 120.0):
        rt = self.runtimes.get(server)
        if rt is None or rt.status != "running" or rt.session is None:
            raise McpError(503, "mcp_unavailable", f"Server '{server}' tidak berjalan.")
        if not self.tool_enabled(server, tool):
            raise McpError(403, "forbidden", f"Tool '{server}{SEP}{tool}' dinonaktifkan.")
        result = await rt.session.call_tool(tool, arguments, read_timeout_seconds=timeout)
        return convert_result(result)


def _describe(e: BaseException) -> str:
    subs = getattr(e, "exceptions", None)
    if subs:
        return "; ".join(_describe(s) for s in subs)[:300]
    return f"{type(e).__name__}: {e}"[:300]


__all__ = ["McpManager", "McpError", "parse_config", "convert_result", "SEP", "time"]
