"""Optional physical kill switch: Ctrl+Alt+Shift+K on the host keyboard (KILL_HOTKEY=true)."""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, Protocol

log = logging.getLogger("dudung.hotkey")

COMBO = "<ctrl>+<alt>+<shift>+k"


class Listener(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...


ListenerFactory = Callable[[str, Callable[[], None]], Listener]


def _pynput_listener(combo: str, on_fire: Callable[[], None]) -> Listener:
    from pynput import keyboard

    return keyboard.GlobalHotKeys({combo: on_fire})


class KillHotkey:
    """Runs `action` on the event loop whenever the combo is pressed (the listener has its own thread)."""

    def __init__(
        self,
        action: Callable[[], Awaitable[object]],
        loop: asyncio.AbstractEventLoop,
        factory: ListenerFactory = _pynput_listener,
    ) -> None:
        self._action, self._loop, self._factory = action, loop, factory
        self._listener: Listener | None = None

    def fire(self) -> None:
        """Called from the listener thread."""
        if self._loop.is_closed():
            return
        fut = asyncio.run_coroutine_threadsafe(self._action(), self._loop)
        fut.add_done_callback(self._log_result)

    @staticmethod
    def _log_result(fut) -> None:
        if not fut.cancelled() and fut.exception():
            log.error("Kill hotkey gagal: %s", fut.exception())

    def start(self) -> bool:
        try:
            self._listener = self._factory(COMBO, self.fire)
            self._listener.start()
        except Exception as exc:  # no desktop session, missing permissions
            log.warning("Kill hotkey tidak aktif: %s", exc)
            self._listener = None
            return False
        log.info("Kill hotkey aktif: Ctrl+Alt+Shift+K")
        return True

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            finally:
                self._listener = None
