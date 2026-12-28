"""Canonical key names accepted on /ws/control (contract section 4.2)."""
from __future__ import annotations

import string

MODIFIERS = ("ctrl", "shift", "alt", "win")
NAMED = {
    "enter", "esc", "tab", "space", "backspace", "delete", "home", "end", "pageup", "pagedown",
    "up", "down", "left", "right", "capslock", "printscreen", "insert",
}
FKEYS = {f"f{i}" for i in range(1, 25)}
ALIASES = {
    "return": "enter", "escape": "esc", "control": "ctrl", "cmd": "win", "meta": "win", "super": "win",
    "del": "delete", "pgup": "pageup", "pgdn": "pagedown", "bksp": "backspace", " ": "space",
    "windows": "win", "prtsc": "printscreen", "ins": "insert",
}
VALID = set(MODIFIERS) | NAMED | FKEYS | set(string.ascii_lowercase) | set(string.digits)


class UnsupportedKey(ValueError):
    pass


def normalize(name: str) -> str:
    key = str(name).strip().lower() if name != " " else " "
    key = ALIASES.get(key, key)
    if key not in VALID:
        raise UnsupportedKey(f"Tombol tidak didukung: {name!r}")
    return key


def normalize_combo(keys: list[str]) -> list[str]:
    combo = [normalize(k) for k in keys]
    if set(combo) >= {"ctrl", "alt", "delete"}:
        raise UnsupportedKey("ctrl+alt+delete tidak didukung")
    return combo


def audit_worthy(combo: list[str]) -> bool:
    s = set(combo)
    return "win" in s and bool(s & {"r", "x"})
