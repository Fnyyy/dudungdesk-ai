"""Shared runtime state: lock flag, JWT epoch, revocations, WebSocket registry."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from fastapi import WebSocket

from app.config import Settings

log = logging.getLogger("dudung.state")

ShutdownHook = Callable[[], Awaitable[int | None]]


@dataclass
class Conn:
    kind: str  # screen | control | chat
    ws: WebSocket
    jti: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)


class ConnectionRegistry:
    def __init__(self) -> None:
        self._conns: dict[str, Conn] = {}

    async def register(self, kind: str, ws: WebSocket, jti: str, single: bool = False) -> Conn:
        if single:
            for old in [c for c in self._conns.values() if c.kind == kind]:
                self._conns.pop(old.id, None)
                await _safe_close(old.ws, 4009, "replaced")
        conn = Conn(kind=kind, ws=ws, jti=jti)
        self._conns[conn.id] = conn
        return conn

    def unregister(self, conn: Conn) -> None:
        self._conns.pop(conn.id, None)

    def count(self, kind: str | None = None) -> int:
        return sum(1 for c in self._conns.values() if kind is None or c.kind == kind)

    async def close_all(self, code: int, reason: str = "") -> int:
        conns = list(self._conns.values())
        self._conns.clear()
        await asyncio.gather(*(_safe_close(c.ws, code, reason) for c in conns))
        return len(conns)

    async def close_jti(self, jti: str, code: int, reason: str = "") -> None:
        for c in [c for c in self._conns.values() if c.jti == jti]:
            self._conns.pop(c.id, None)
            await _safe_close(c.ws, code, reason)


async def _safe_close(ws: WebSocket, code: int, reason: str) -> None:
    try:
        await ws.close(code=code, reason=reason)
    except Exception:  # already closed / transport gone
        pass


class AppState:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.started_at = time.time()
        self.connections = ConnectionRegistry()
        self.revoked_jtis: set[str] = set()
        self.active_monitor = 1  # shared between /ws/screen and /ws/control
        self.shutdown_hooks: list[ShutdownHook] = []
        self._file = settings.data_path / "auth_state.json"
        self.epoch = 0
        self.locked = False
        self._load()
        from app.auth.service import AuthService

        self.auth = AuthService(settings, lambda: self.epoch, lambda jti: jti in self.revoked_jtis)
        self._init_phase2()

    def _init_phase2(self) -> None:
        from app.ai.anthropic_provider import AnthropicProvider
        from app.ai.gemini_provider import GeminiProvider
        from app.ai.history import History
        from app.ai.orchestrator import ChatService
        from app.mcp.manager import McpManager
        from app.security.audit import AuditLog
        from app.security.hitl import ApprovalBroker
        from app.security.risk import PolicyStore

        s, d = self.settings, self.settings.data_path
        self.audit = AuditLog(d / "audit.log")
        self.policy = PolicyStore(d / "policy.json", s.approval_timeout_s, s.allow_policy_downgrade)
        self.broker = ApprovalBroker()
        self.history = History(d / "chat.db")
        self.mcp = McpManager(Path(s.mcp_config_path), d / "mcp_state.json", s.mcp_start_timeout_s)
        self.providers = {
            "gemini": GeminiProvider(s.gemini_api_key, s.gemini_model, s.gemini_thinking_level),
            "anthropic": AnthropicProvider(s.anthropic_api_key, s.anthropic_model),
        }
        self.chat = ChatService(self)
        self.register_shutdown_hook(self.mcp.kill_all)
        # Phase 3: replaceable in tests so nothing touches the real speakers / session
        from app.system import windows

        self.volume: windows.VolumeBackend = windows.PycawVolume()
        self.lock_screen: Callable[[], bool] = windows.lock_workstation
        from app.system.hotkey import _pynput_listener

        self.hotkey = None
        self.hotkey_factory = _pynput_listener

    # persisted so a restart neither resurrects old tokens nor silently unlocks
    def _load(self) -> None:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
            self.epoch = int(data.get("epoch", 0))
            self.locked = bool(data.get("locked", False))
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        try:
            self._file.write_text(
                json.dumps({"epoch": self.epoch, "locked": self.locked}), encoding="utf-8"
            )
        except OSError:
            log.warning("Gagal menyimpan auth_state.json")

    def register_shutdown_hook(self, hook: ShutdownHook) -> None:
        self.shutdown_hooks.append(hook)

    async def engage_kill_switch(self, reason: str | None = None, source: str = "api") -> dict[str, int]:
        """Lock, revoke every token, drop every WebSocket, run MCP kill hooks."""
        self.locked = True
        self.epoch += 1
        self._save()
        denied = self.broker.deny_all("killed")
        self.chat.cancel_all()
        self.audit.write("kill_switch", source=source, reason=reason, pending_approvals_denied=denied)
        closed = await self.connections.close_all(4001, "kill_switch")
        killed = 0
        for hook in self.shutdown_hooks:
            try:
                killed += int(await hook() or 0)
            except Exception:
                log.exception("Shutdown hook gagal")
        return {"closed_ws": closed, "mcp_processes_killed": killed, "pending_approvals_denied": denied}

    def unlock(self) -> None:
        self.locked = False
        self._save()

