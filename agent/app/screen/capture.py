"""Screen capture (mss) + adaptive JPEG/WebP encoding (Pillow)."""
from __future__ import annotations

import hashlib
import io
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import mss
from PIL import Image

from app.screen.protocol import FMT_JPEG, FMT_WEBP, FORMAT_IDS, StreamConfig

_tls = threading.local()  # mss handles are thread-bound on Windows


def _sct() -> mss.base.MSSBase:
    if getattr(_tls, "sct", None) is None:
        _tls.sct = (getattr(mss, "MSS", None) or mss.mss)()
    return _tls.sct


@dataclass(frozen=True)
class Monitor:
    index: int  # 1-based
    left: int
    top: int
    width: int
    height: int
    primary: bool = False

    def public(self) -> dict:
        return {
            "index": self.index, "left": self.left, "top": self.top,
            "width": self.width, "height": self.height, "primary": self.primary,
        }


def list_monitors() -> list[Monitor]:
    mons = _sct().monitors[1:]
    primary_idx = next((i for i, m in enumerate(mons) if m["left"] == 0 and m["top"] == 0), 0)
    return [
        Monitor(i + 1, m["left"], m["top"], m["width"], m["height"], i == primary_idx)
        for i, m in enumerate(mons)
    ]


@dataclass
class Grab:
    image: Image.Image
    digest: bytes


def grab(monitor: int) -> Grab:
    sct = _sct()
    mons = sct.monitors
    if not 1 <= monitor < len(mons):
        monitor = 1
    shot = sct.grab(mons[monitor])
    digest = hashlib.blake2b(shot.bgra, digest_size=8).digest()
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    return Grab(img, digest)


def encode(img: Image.Image, cfg: StreamConfig) -> tuple[bytes, int, int, int]:
    """Return (payload, width, height, format_id) after scaling per cfg."""
    if cfg.scale < 0.999:
        w = max(1, round(img.width * cfg.scale))
        h = max(1, round(img.height * cfg.scale))
        img = img.resize((w, h), Image.BILINEAR)
    buf = io.BytesIO()
    if cfg.format == "webp":
        img.save(buf, "WEBP", quality=cfg.quality, method=2)
    else:
        img.save(buf, "JPEG", quality=cfg.quality, optimize=False)
    return buf.getvalue(), img.width, img.height, FORMAT_IDS[cfg.format]


class CaptureWorker:
    """Owns a single thread so the mss handle always lives on the same thread."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture")

    def grab(self, monitor: int) -> Grab:
        return self._pool.submit(grab, monitor).result()

    def run(self, fn, *a):
        return self._pool.submit(fn, *a)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def snapshot_bytes(monitor: int, fmt: str, quality: int, scale: float) -> tuple[bytes, int, int, int]:
    cfg = StreamConfig(quality=quality, scale=scale, format=fmt, monitor=monitor)
    return encode(grab(monitor).image, cfg)


__all__ = ["Monitor", "list_monitors", "grab", "encode", "CaptureWorker", "snapshot_bytes", "FMT_JPEG", "FMT_WEBP"]

