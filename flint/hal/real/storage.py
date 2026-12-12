import os
import sqlite3
import threading
from pathlib import Path


from flint.core.paths import flint_home
from flint.hal.ports import StoragePort


class RealStorageHAL(StoragePort):
    def __init__(self, db_path: str | None = None):
        if db_path is None:
            env = os.environ.get("FLINT_STORAGE_PATH")
            db_path = env if env else str(flint_home() / "storage.db")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS kv "
                "(tool_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                "PRIMARY KEY (tool_id, key))"
            )

    def get(self, ctx, tool_id: str, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM kv WHERE tool_id=? AND key=?", (tool_id, key)
            ).fetchone()
            return row[0] if row else None

    def set(self, ctx, tool_id: str, key: str, value: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO kv (tool_id, key, value) VALUES (?,?,?)",
                    (tool_id, key, value),
                )

    def delete(self, ctx, tool_id: str, key: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "DELETE FROM kv WHERE tool_id=? AND key=?", (tool_id, key)
                )
