import sqlite3
import os
import threading


from flint.hal.ports import StoragePort


class MockStorageHAL(StoragePort):
    def __init__(self):
        db_path = os.environ.get("FLINT_STORAGE_PATH", ":memory:")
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
