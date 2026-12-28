"""OS-level input. `InputDriver` is the seam: tests use a fake, production uses pynput."""
from __future__ import annotations

import ctypes
import sys
from typing import Protocol


class InputDriver(Protocol):
    def move_rel(self, dx: int, dy: int) -> None: ...
    def move_abs(self, x: int, y: int) -> None: ...
    def click(self, button: str, count: int = 1) -> None: ...
    def press(self, button: str) -> None: ...
    def release(self, button: str) -> None: ...
    def scroll(self, dx: int, dy: int) -> None: ...
    def key(self, key: str, action: str = "press") -> None: ...
    def hotkey(self, keys: list[str]) -> None: ...
    def type_text(self, text: str) -> None: ...


def make_dpi_aware() -> None:
    """Make pixel coordinates physical (matches mss). Safe to call repeatedly."""
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class PynputDriver:
    _PYNPUT_NAMES = {
        "win": "cmd", "pageup": "page_up", "pagedown": "page_down", "capslock": "caps_lock",
        "printscreen": "print_screen",
    }

    def __init__(self) -> None:
        make_dpi_aware()
        from pynput import keyboard, mouse  # lazy: needs a desktop session

        self._kb, self._ms = keyboard, mouse
        self.kb = keyboard.Controller()
        self.ms = mouse.Controller()
        self._btn = {"left": mouse.Button.left, "right": mouse.Button.right, "middle": mouse.Button.middle}

    # mouse
    def move_rel(self, dx: int, dy: int) -> None:
        self.ms.move(dx, dy)

    def move_abs(self, x: int, y: int) -> None:
        self.ms.position = (x, y)

    def click(self, button: str, count: int = 1) -> None:
        self.ms.click(self._btn[button], count)

    def press(self, button: str) -> None:
        self.ms.press(self._btn[button])

    def release(self, button: str) -> None:
        self.ms.release(self._btn[button])

    def scroll(self, dx: int, dy: int) -> None:
        self.ms.scroll(dx, dy)

    # keyboard
    def _k(self, name: str):
        if len(name) == 1:
            return self._kb.KeyCode.from_char(name)
        return getattr(self._kb.Key, self._PYNPUT_NAMES.get(name, name))

    def key(self, key: str, action: str = "press") -> None:
        k = self._k(key)
        if action == "down":
            self.kb.press(k)
        elif action == "up":
            self.kb.release(k)
        else:
            self.kb.press(k)
            self.kb.release(k)

    def hotkey(self, keys: list[str]) -> None:
        ks = [self._k(k) for k in keys]
        pressed = []
        try:
            for k in ks:
                self.kb.press(k)
                pressed.append(k)
        finally:
            for k in reversed(pressed):
                self.kb.release(k)

    def type_text(self, text: str) -> None:
        self.kb.type(text)  # pynput sends non-ASCII via KEYEVENTF_UNICODE (no clipboard)
