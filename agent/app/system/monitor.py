"""Read-only host telemetry (psutil). All functions are blocking; call them via a thread."""
from __future__ import annotations

import platform
import socket
import threading
import time
from datetime import datetime, timezone

import psutil

_MB = 1024 * 1024
_GB = 1024 * 1024 * 1024
_lock = threading.Lock()
_net_prev: tuple[float, int, int] | None = None
_procs: dict[int, psutil.Process] = {}  # kept between calls: cpu_percent is a delta since the last call

psutil.cpu_percent(interval=None)  # prime so the first real call is meaningful


def _disks() -> list[dict]:
    out = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            u = psutil.disk_usage(part.mountpoint)
        except OSError:  # empty card reader, locked volume
            continue
        out.append({
            "mount": part.mountpoint, "total_gb": round(u.total / _GB, 1),
            "used_gb": round(u.used / _GB, 1), "percent": u.percent,
        })
    return out


def _battery() -> dict:
    try:
        b = psutil.sensors_battery()
    except (AttributeError, OSError):
        b = None
    if b is None:
        return {"present": False, "percent": None, "plugged": None, "secs_left": None}
    secs = b.secsleft if isinstance(b.secsleft, int) and b.secsleft >= 0 else None
    return {"present": True, "percent": round(b.percent), "plugged": b.power_plugged, "secs_left": secs}


def _network() -> dict:
    global _net_prev
    io = psutil.net_io_counters()
    now = time.monotonic()
    up = down = 0.0
    with _lock:
        if _net_prev is not None:
            dt = now - _net_prev[0]
            if dt > 0.05:
                up = max(0, io.bytes_sent - _net_prev[1]) * 8 / 1000 / dt
                down = max(0, io.bytes_recv - _net_prev[2]) * 8 / 1000 / dt
        _net_prev = (now, io.bytes_sent, io.bytes_recv)
    ifaces = []
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        if name in stats and not stats[name].isup:
            continue
        for a in addrs:
            if a.family == socket.AF_INET and not a.address.startswith("127."):
                ifaces.append({"name": name, "ipv4": a.address})
    return {
        "sent_bytes": io.bytes_sent, "recv_bytes": io.bytes_recv,
        "up_kbps": round(up, 1), "down_kbps": round(down, 1), "interfaces": ifaces,
    }


def stats() -> dict:
    freq = psutil.cpu_freq()
    vm = psutil.virtual_memory()
    return {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hostname": platform.node(),
        "cpu": {
            "percent": psutil.cpu_percent(interval=None),
            "cores": psutil.cpu_count(logical=True),
            "freq_mhz": round(freq.current) if freq else None,
        },
        "memory": {"total_mb": round(vm.total / _MB), "used_mb": round(vm.used / _MB), "percent": vm.percent},
        "disk": _disks(),
        "battery": _battery(),
        "network": _network(),
    }


def processes(limit: int = 15) -> list[dict]:
    """Top processes by CPU (ties and idle samples fall back to memory)."""
    rows = []
    seen = set()
    ncpu = psutil.cpu_count(logical=True) or 1
    for p in psutil.process_iter(["pid", "name"]):
        pid = p.info["pid"]
        if pid == 0:  # System Idle Process would always "win" with 100 percent
            continue
        seen.add(pid)
        proc = _procs.setdefault(pid, p)
        try:
            cpu = proc.cpu_percent(interval=None) / ncpu  # normalise to 0-100 of the whole machine
            mem = proc.memory_info().rss / _MB
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        rows.append({"pid": pid, "name": p.info["name"] or "?", "cpu_percent": round(cpu, 1), "memory_mb": round(mem, 1)})
    for gone in set(_procs) - seen:
        _procs.pop(gone, None)
    rows.sort(key=lambda r: (r["cpu_percent"], r["memory_mb"]), reverse=True)
    return rows[:limit]
