"""Windows-only controls: master volume (pycaw) and workstation lock.

Everything goes through `VolumeBackend` / `lock_workstation` so tests never touch the real speakers.
"""
from __future__ import annotations

import ctypes
import sys
from typing import Protocol


class SystemUnavailable(RuntimeError):
    """Feature not available on this host (non-Windows, no audio device, ...)."""


class VolumeBackend(Protocol):
    def get(self) -> tuple[float, bool]: ...
    def set_level(self, level: float) -> None: ...
    def set_muted(self, muted: bool) -> None: ...


class PycawVolume:
    """Master endpoint volume of the default speakers. COM is initialised per call (worker thread)."""

    def _endpoint(self):
        if sys.platform != "win32":
            raise SystemUnavailable("Kontrol volume hanya untuk Windows.")
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            try:
                comtypes.CoInitialize()
            except OSError:
                pass  # already initialised in another mode on this thread
            return AudioUtilities.GetSpeakers().EndpointVolume
        except Exception as exc:  # no audio device, driver glitch
            raise SystemUnavailable(f"Perangkat audio tidak tersedia: {exc}") from exc

    def get(self) -> tuple[float, bool]:
        ep = self._endpoint()
        return float(ep.GetMasterVolumeLevelScalar()), bool(ep.GetMute())

    def set_level(self, level: float) -> None:
        self._endpoint().SetMasterVolumeLevelScalar(level, None)

    def set_muted(self, muted: bool) -> None:
        self._endpoint().SetMute(1 if muted else 0, None)


def apply_volume(backend: VolumeBackend, level: float | None, delta: float | None, muted: bool | None) -> dict:
    """Apply exactly one of level / delta / muted and return the resulting state."""
    if level is not None:
        backend.set_level(min(1.0, max(0.0, level)))
    elif delta is not None:
        cur, _ = backend.get()
        backend.set_level(min(1.0, max(0.0, cur + delta)))
    elif muted is not None:
        backend.set_muted(muted)
    cur, is_muted = backend.get()
    return {"level": round(cur, 2), "muted": is_muted}


def lock_workstation() -> bool:
    if sys.platform != "win32":
        raise SystemUnavailable("Lock workstation hanya untuk Windows.")
    return bool(ctypes.windll.user32.LockWorkStation())
