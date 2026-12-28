"""Event schema + dispatcher for /ws/control (contract section 4)."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import deque
from typing import Annotated, Callable, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.control.clipboard import ClipboardAccess
from app.control.input_driver import InputDriver
from app.control.keymap import UnsupportedKey, audit_worthy, normalize, normalize_combo
from app.screen.capture import Monitor

audit = logging.getLogger("dudung.audit")
log = logging.getLogger("dudung.control")

Button = Literal["left", "right", "middle"]
Num = Annotated[float, Field(allow_inf_nan=False)]
Unit = Annotated[float, Field(ge=0.0, le=1.0)]
MAX_MOVE = 5000
INLINE_TEXT_MAX = 64  # longer text goes through clipboard-paste (with backup/restore)


class _Base(BaseModel):
    id: str | None = Field(default=None, max_length=64)


class MouseMove(_Base):
    type: Literal["mouse_move"]
    dx: Num
    dy: Num


class MouseAbs(_Base):
    type: Literal["mouse_abs"]
    x: Unit
    y: Unit
    monitor: int | None = Field(default=None, ge=1)


class MouseTap(_Base):
    type: Literal["mouse_tap"]
    x: Unit
    y: Unit
    button: Button = "left"
    count: int = Field(default=1, ge=1, le=3)
    monitor: int | None = Field(default=None, ge=1)


class MouseClick(_Base):
    type: Literal["mouse_click"]
    button: Button = "left"
    count: int = Field(default=1, ge=1, le=3)


class MouseDown(_Base):
    type: Literal["mouse_down"]
    button: Button = "left"


class MouseUp(_Base):
    type: Literal["mouse_up"]
    button: Button = "left"


class Scroll(_Base):
    type: Literal["scroll"]
    dx: Num = 0.0
    dy: Num


class Key(_Base):
    type: Literal["key"]
    key: str = Field(max_length=20)
    action: Literal["press", "down", "up"] = "press"


class Hotkey(_Base):
    type: Literal["hotkey"]
    keys: list[str] = Field(min_length=1, max_length=6)


class Text(_Base):
    type: Literal["text"]
    text: str = Field(min_length=1, max_length=2000)


Event = Annotated[
    Union[MouseMove, MouseAbs, MouseTap, MouseClick, MouseDown, MouseUp, Scroll, Key, Hotkey, Text],
    Field(discriminator="type"),
]
_adapter: TypeAdapter = TypeAdapter(Event)


class ControlError(Exception):
    def __init__(self, code: str, message: str, id: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.id = code, message, id


class RateLimiter:
    """Sliding window: at most `limit` events per `window` seconds."""

    def __init__(self, limit: int, window: float = 1.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit, self.window, self.clock = limit, window, clock
        self._hits: deque[float] = deque()

    def allow(self) -> bool:
        now = self.clock()
        while self._hits and now - self._hits[0] > self.window:
            self._hits.popleft()
        if len(self._hits) >= self.limit:
            return False
        self._hits.append(now)
        return True


class Dispatcher:
    def __init__(
        self,
        driver: InputDriver,
        clipboard: ClipboardAccess | None,
        get_monitors: Callable[[], list[Monitor]],
        get_active_monitor: Callable[[], int],
        paste_delay: float = 0.25,
    ) -> None:
        self.driver, self.clipboard = driver, clipboard
        self.get_monitors, self.get_active_monitor = get_monitors, get_active_monitor
        self.paste_delay = paste_delay
        self._px = self._py = 0.0  # pending (coalesced) relative motion
        self._sx = self._sy = 0.0  # scroll remainder (notches)
        self._text_lock = asyncio.Lock()

    # ---- coalesced relative motion ---------------------------------------
    def flush_moves(self) -> None:
        dx, dy = int(self._px), int(self._py)  # truncate toward zero, carry remainder
        if dx or dy:
            self._px -= dx
            self._py -= dy
            self.driver.move_rel(dx, dy)

    # ---- helpers -----------------------------------------------------------
    def _monitor(self, index: int | None) -> Monitor:
        mons = self.get_monitors()
        if not mons:
            raise ControlError("input_failed", "Tidak ada monitor.")
        want = index or self.get_active_monitor()
        return next((m for m in mons if m.index == want), mons[0])

    def _abs(self, x: float, y: float, monitor: int | None) -> tuple[int, int]:
        m = self._monitor(monitor)
        return m.left + round(x * (m.width - 1)), m.top + round(y * (m.height - 1))

    # ---- entry point -------------------------------------------------------
    async def handle(self, raw: dict) -> str | None:
        """Execute one event. Returns the event id (for ack) or raises ControlError."""
        try:
            ev = _adapter.validate_python(raw)
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3])
            raise ControlError("invalid_event", msg, raw.get("id") if isinstance(raw.get("id"), str) else None)
        try:
            await self._run(ev)
        except ControlError as e:
            e.id = e.id or ev.id
            raise
        except UnsupportedKey as e:
            raise ControlError("unsupported_key", str(e), ev.id)
        except Exception as e:  # pynput/OS failures (e.g. UAC secure desktop)
            log.warning("input gagal: %r", e)
            raise ControlError("secure_desktop" if isinstance(e, OSError) else "input_failed", str(e), ev.id)
        return ev.id

    async def _run(self, ev) -> None:
        d = self.driver
        if isinstance(ev, MouseMove):
            self._px += max(-MAX_MOVE, min(MAX_MOVE, ev.dx))
            self._py += max(-MAX_MOVE, min(MAX_MOVE, ev.dy))
            return  # applied by the flusher at <=120 Hz
        self.flush_moves()  # keep ordering: pending motion happens before this event
        if isinstance(ev, MouseAbs):
            d.move_abs(*self._abs(ev.x, ev.y, ev.monitor))
        elif isinstance(ev, MouseTap):
            d.move_abs(*self._abs(ev.x, ev.y, ev.monitor))
            d.click(ev.button, ev.count)
        elif isinstance(ev, MouseClick):
            d.click(ev.button, ev.count)
        elif isinstance(ev, MouseDown):
            d.press(ev.button)
        elif isinstance(ev, MouseUp):
            d.release(ev.button)
        elif isinstance(ev, Scroll):
            self._sx += ev.dx
            self._sy += ev.dy
            ix, iy = int(self._sx), int(self._sy)
            if ix or iy:
                self._sx -= ix
                self._sy -= iy
                d.scroll(ix, iy)
        elif isinstance(ev, Key):
            d.key(normalize(ev.key), ev.action)
        elif isinstance(ev, Hotkey):
            combo = normalize_combo(ev.keys)
            if audit_worthy(combo):
                audit.info("hotkey sensitif: %s", "+".join(combo))
            d.hotkey(combo)
        elif isinstance(ev, Text):
            await self.type_text(ev.text)

    # ---- text --------------------------------------------------------------
    async def type_text(self, text: str) -> None:
        async with self._text_lock:  # serialize so clipboard backup/restore never interleave
            if len(text) <= INLINE_TEXT_MAX or self.clipboard is None:
                await asyncio.to_thread(self.driver.type_text, text)
                return
            snap = await asyncio.to_thread(self.clipboard.snapshot)
            if snap is None:  # non-text clipboard can't be restored: don't touch it
                await asyncio.to_thread(self.driver.type_text, text)
                return
            try:
                await asyncio.to_thread(self.clipboard.set_text, text)
                await asyncio.sleep(0.05)
                await asyncio.to_thread(self.driver.hotkey, ["ctrl", "v"])
                await asyncio.sleep(self.paste_delay)  # let the target app read the clipboard
            finally:
                await asyncio.to_thread(self.clipboard.restore, snap)


__all__ = ["Dispatcher", "ControlError", "RateLimiter", "math"]
