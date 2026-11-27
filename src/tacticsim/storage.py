"""Small SQLite-backed history store with one short-lived connection per call.

Replace this class with any object exposing ``init/save/get/list/delete`` to
switch back ends (for example PostgreSQL in a deployment).
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

DEFAULT_DB = Path.home() / ".tacticsim" / "history.db"


class Storage:
    """Tiny replaceable history interface backed by SQLite."""

    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        self.db_path = str(db_path or os.environ.get("TACTICSIM_DB") or DEFAULT_DB)

    def _connect(self) -> sqlite3.Connection:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    def init(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    name TEXT NOT NULL,
                    score REAL NOT NULL,
                    rating TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
                """
            )

    def save(self, result: dict[str, Any]) -> int:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "INSERT INTO analyses (created_at, name, score, rating, payload) VALUES (?, ?, ?, ?, ?)",
                (
                    result.get("generated_at", ""),
                    result.get("name", ""),
                    float(result.get("summary", {}).get("score", 0.0)),
                    result.get("summary", {}).get("rating", "none"),
                    json.dumps(result, ensure_ascii=False),
                ),
            )
            return int(cursor.lastrowid)

    def get(self, analysis_id: int) -> dict[str, Any] | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT id, payload FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if row is None:
            return None
        result = json.loads(row["payload"])
        result["id"] = row["id"]
        return result

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT id, created_at, name, score, rating FROM analyses ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def delete(self, analysis_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
            return cursor.rowcount > 0
