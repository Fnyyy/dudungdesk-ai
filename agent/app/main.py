from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.ai import router as ai_router
from app.ai import ws as chat_ws
from app.auth import router as auth_router
from app.mcp import router as mcp_router
from app.security import router as security_router
from app.config import Settings, get_settings
from app.control import ws as control_ws
from app.errors import install_error_handlers
from app.screen import router as screen_router
from app.screen import ws as screen_ws
from app.state import AppState
from app.system import killswitch
from app.system import router as system_router
from app.system.hotkey import KillHotkey

VERSION = "1.0.1"
log = logging.getLogger("dudung")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    state = AppState(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log.info("DudungDesk host agent %s di %s:%s", VERSION, settings.host, settings.port)
        await state.mcp.start()
        if settings.kill_hotkey:
            async def _hotkey_kill() -> None:
                if not state.locked:
                    await state.engage_kill_switch("hotkey", "hotkey")

            state.hotkey = KillHotkey(_hotkey_kill, asyncio.get_running_loop(), state.hotkey_factory)
            state.hotkey.start()
        yield
        if state.hotkey is not None:
            state.hotkey.stop()
        state.chat.cancel_all()
        await state.connections.close_all(1001, "shutdown")
        await state.mcp.stop()
        state.history.close()

    app = FastAPI(title="DudungDesk Host Agent", version=VERSION, lifespan=lifespan)
    app.state.dudung = state
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/api/health", tags=["health"])
    async def health() -> dict:
        import platform

        return {
            "status": "ok", "version": VERSION, "contract_version": VERSION,
            "locked": state.locked, "uptime_s": int(time.time() - state.started_at),
            "platform": platform.platform(terse=True),
        }

    app.include_router(auth_router.router)
    app.include_router(screen_router.router)
    app.include_router(screen_ws.router)
    app.include_router(control_ws.router)
    app.include_router(mcp_router.router)
    app.include_router(security_router.router)
    app.include_router(ai_router.router)
    app.include_router(chat_ws.router)
    app.include_router(system_router.router)
    app.include_router(killswitch.router)

    # Serve built PWA directly from FastAPI so Tailscale Serve hits Uvicorn directly
    # without an intermediate Node proxy dropping mobile WebSockets.
    web_dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if web_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(web_dist), html=True), name="pwa")

    return app


app = create_app()
