"""SQLite conversation store (stdlib sqlite3 behind a lock, called via asyncio.to_thread)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class History:
    def __init__(self, path: Path) -> None:
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations(
                  id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL, provider_state TEXT NOT NULL DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS messages(
                  id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                  seq INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, seq);
                """
            )
            self._db.execute("PRAGMA foreign_keys=ON")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- sync core -------------------------------------------------------------
    def _create(self, title: str) -> str:
        cid, now = str(uuid.uuid4()), _now()
        with self._lock:
            self._db.execute(
                "INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", (cid, title[:80], now, now)
            )
            self._db.commit()
        return cid

    def _exists(self, cid: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone() is not None

    def _list(self, limit: int, offset: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                """SELECT c.id,c.title,c.updated_at,(SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS n
                   FROM conversations c ORDER BY c.updated_at DESC LIMIT ? OFFSET ?""",
                (limit, offset),
            ).fetchall()
        return [{"id": r["id"], "title": r["title"], "updated_at": r["updated_at"], "message_count": r["n"]} for r in rows]

    def _get(self, cid: str) -> dict[str, Any] | None:
        with self._lock:
            c = self._db.execute("SELECT id,title FROM conversations WHERE id=?", (cid,)).fetchone()
            if c is None:
                return None
            rows = self._db.execute(
                "SELECT id,role,content,created_at FROM messages WHERE conversation_id=? ORDER BY seq", (cid,)
            ).fetchall()
        return {
            "id": c["id"], "title": c["title"],
            "messages": [
                {"id": r["id"], "role": r["role"], "content": json.loads(r["content"]), "created_at": r["created_at"]}
                for r in rows
            ],
        }

    def _delete(self, cid: str) -> bool:
        with self._lock:
            self._db.execute("PRAGMA foreign_keys=ON")
            cur = self._db.execute("DELETE FROM conversations WHERE id=?", (cid,))
            self._db.commit()
            return cur.rowcount > 0

    def _append(self, cid: str, role: str, content: list[dict[str, Any]]) -> str:
        mid, now = str(uuid.uuid4()), _now()
        with self._lock:
            seq = self._db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM messages WHERE conversation_id=?", (cid,)).fetchone()[0]
            self._db.execute(
                "INSERT INTO messages(id,conversation_id,seq,role,content,created_at) VALUES(?,?,?,?,?,?)",
                (mid, cid, seq, role, json.dumps(content, ensure_ascii=False), now),
            )
            self._db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, cid))
            self._db.commit()
        return mid

    def _state(self, cid: str) -> dict[str, Any]:
        with self._lock:
            r = self._db.execute("SELECT provider_state FROM conversations WHERE id=?", (cid,)).fetchone()
        return json.loads(r["provider_state"]) if r else {}

    def _set_state(self, cid: str, state: dict[str, Any]) -> None:
        with self._lock:
            self._db.execute("UPDATE conversations SET provider_state=? WHERE id=?", (json.dumps(state), cid))
            self._db.commit()

    # ---- async facade --------------------------------------------------------------
    async def create(self, title: str) -> str:
        return await asyncio.to_thread(self._create, title)

    async def exists(self, cid: str) -> bool:
        return await asyncio.to_thread(self._exists, cid)

    async def list(self, limit: int, offset: int) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list, limit, offset)

    async def get(self, cid: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get, cid)

    async def delete(self, cid: str) -> bool:
        return await asyncio.to_thread(self._delete, cid)

    async def append(self, cid: str, role: str, content: list[dict[str, Any]]) -> str:
        return await asyncio.to_thread(self._append, cid, role, content)

    async def state(self, cid: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._state, cid)

    async def set_state(self, cid: str, state: dict[str, Any]) -> None:
        await asyncio.to_thread(self._set_state, cid, state)
