"""Append-only JSON-lines audit log (data/audit.log)."""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("dudung.audit")


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def write(self, type: str, **fields: Any) -> dict[str, Any]:
        entry = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "type": type}
        entry.update({k: v for k, v in fields.items() if v is not None})
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            try:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                log.exception("Gagal menulis audit log")
        return entry

    def tail(self, limit: int = 100) -> list[dict[str, Any]]:
        """Newest first."""
        with self._lock:
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return []
        out: list[dict[str, Any]] = []
        for ln in reversed(lines):
            if len(out) >= limit:
                break
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
        return out
