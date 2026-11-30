import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional


class SnapshotStore:
    """Small SQLite persistence layer for the latest game state and audit events."""

    def __init__(self, db_path: Path, enabled: bool = True):
        self.db_path = db_path
        self.enabled = enabled
        self.db_path.parent.mkdir(exist_ok=True)
        if self.enabled:
            self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def load_latest(self) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM snapshots WHERE id = 'latest'").fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            return None

    def save_latest(self, state: Dict[str, Any]) -> None:
        if not self.enabled:
            return
        payload = json.dumps(state, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO snapshots(id, payload, updated_at)
                VALUES('latest', ?, ?)
                ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at
                """,
                (payload, time.time()),
            )
            conn.commit()

    def log_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO events(event_type, payload, created_at) VALUES(?, ?, ?)",
                (event_type, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            conn.commit()
