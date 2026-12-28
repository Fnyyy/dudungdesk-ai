"""Binary frame header + preset/config logic for /ws/screen (contract section 3)."""
from __future__ import annotations

import struct
from dataclasses import dataclass, replace
from typing import Any

HEADER_FMT = ">BBHHI"  # version, format, width, height, seq  (big-endian)
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 10
PROTO_VERSION = 1
FMT_JPEG, FMT_WEBP = 0, 1
FORMAT_IDS = {"jpeg": FMT_JPEG, "webp": FMT_WEBP}
MAX_DIM = 0xFFFF
SEQ_MOD = 1 << 32

PRESETS: dict[str, dict[str, Any]] = {
    "low": {"quality": 40, "scale": 0.5, "fps": 8},
    "medium": {"quality": 65, "scale": 0.75, "fps": 15},
    "high": {"quality": 85, "scale": 1.0, "fps": 24},
}


def pack_frame(fmt: int, width: int, height: int, seq: int, payload: bytes) -> bytes:
    if fmt not in (FMT_JPEG, FMT_WEBP):
        raise ValueError("format tidak dikenal")
    if not (0 < width <= MAX_DIM and 0 < height <= MAX_DIM):
        raise ValueError("dimensi di luar jangkauan u16")
    return struct.pack(HEADER_FMT, PROTO_VERSION, fmt, width, height, seq % SEQ_MOD) + payload


def unpack_frame(data: bytes) -> tuple[dict[str, int], bytes]:
    if len(data) < HEADER_SIZE:
        raise ValueError("frame terlalu pendek")
    ver, fmt, w, h, seq = struct.unpack_from(HEADER_FMT, data)
    return {"version": ver, "format": fmt, "width": w, "height": h, "seq": seq}, data[HEADER_SIZE:]


def in_flight(last_sent_seq: int, last_ack_seq: int) -> int:
    """Frames sent but not yet acked, tolerant of u32 wrap-around."""
    return (last_sent_seq - last_ack_seq) % SEQ_MOD


@dataclass(frozen=True)
class StreamConfig:
    quality_name: str = "medium"
    quality: int = 65  # encoder quality
    scale: float = 0.75
    fps: int = 15
    format: str = "jpeg"
    monitor: int = 1

    @classmethod
    def from_preset(cls, name: str, **over: Any) -> "StreamConfig":
        return cls(quality_name=name, **PRESETS[name]).with_(**over)

    def with_(self, **kw: Any) -> "StreamConfig":
        return replace(self, **kw)

    def public(self) -> dict[str, Any]:
        return {
            "quality": self.quality_name, "fps": self.fps, "format": self.format,
            "scale": self.scale, "monitor": self.monitor,
        }


def apply_config(cur: StreamConfig, msg: dict[str, Any], monitor_count: int) -> StreamConfig:
    """Return a new config from a client `config` message; raise ValueError on bad input."""
    new = cur
    if (q := msg.get("quality")) is not None:
        if q not in PRESETS:
            raise ValueError("quality harus low|medium|high")
        new = StreamConfig.from_preset(q, format=new.format, monitor=new.monitor)
    if (f := msg.get("format")) is not None:
        if f not in FORMAT_IDS:
            raise ValueError("format harus jpeg|webp")
        new = new.with_(format=f)
    if (fps := msg.get("fps")) is not None:
        if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not 1 <= fps <= 30:
            raise ValueError("fps harus 1-30")
        new = new.with_(fps=int(fps))
    if (sc := msg.get("scale")) is not None:
        if isinstance(sc, bool) or not isinstance(sc, (int, float)) or not 0.25 <= sc <= 1.0:
            raise ValueError("scale harus 0.25-1.0")
        new = new.with_(scale=float(sc))
    if (m := msg.get("monitor")) is not None:
        if isinstance(m, bool) or not isinstance(m, int) or not 1 <= m <= max(1, monitor_count):
            raise ValueError("monitor di luar jangkauan")
        new = new.with_(monitor=m)
    return new
