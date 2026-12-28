"""Clipboard access with snapshot/restore, used by the clipboard-paste text path."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Snapshot:
    text: str | None  # None => clipboard was empty


class ClipboardAccess(Protocol):
    def snapshot(self) -> Snapshot | None:
        """Return a restorable snapshot, or None if the content can't be restored (non-text)."""

    def set_text(self, text: str) -> None: ...

    def restore(self, snap: Snapshot) -> None: ...


class WinClipboard:
    """pywin32-backed clipboard. Only text/empty clipboards are restorable."""

    def __init__(self) -> None:
        import win32clipboard as wc  # lazy: Windows only

        self.wc = wc

    def _open(self) -> None:
        for _ in range(25):  # another process may hold the clipboard briefly
            try:
                self.wc.OpenClipboard()
                return
            except Exception:
                time.sleep(0.02)
        raise RuntimeError("Clipboard sedang dikunci proses lain")

    def snapshot(self) -> Snapshot | None:
        wc = self.wc
        self._open()
        try:
            if wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT):
                return Snapshot(wc.GetClipboardData(wc.CF_UNICODETEXT))
            if wc.CountClipboardFormats() == 0:
                return Snapshot(None)
            return None  # image / files / rich data: cannot be restored faithfully
        finally:
            wc.CloseClipboard()

    def set_text(self, text: str) -> None:
        wc = self.wc
        self._open()
        try:
            wc.EmptyClipboard()
            wc.SetClipboardData(wc.CF_UNICODETEXT, text)
        finally:
            wc.CloseClipboard()

    def restore(self, snap: Snapshot) -> None:
        wc = self.wc
        self._open()
        try:
            wc.EmptyClipboard()
            if snap.text is not None:
                wc.SetClipboardData(wc.CF_UNICODETEXT, snap.text)
        finally:
            wc.CloseClipboard()
