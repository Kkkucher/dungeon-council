"""SQLite-хранилище: кампании (состояние целиком в JSON) и журнал событий (долговременная память)."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .config import DATA, settings
from .module import load_module, validate_module

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  campaign_id TEXT NOT NULL REFERENCES campaigns(id),
  ts REAL NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_campaign ON events(campaign_id, id);
"""


class Store:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or settings.db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # --- кампании ---
    def create_campaign(self, name: str, character_file: str, module_id: str) -> str:
        character = json.loads((DATA / "characters" / character_file).read_text(encoding="utf-8"))
        module = load_module(module_id)
        errors = validate_module(module)
        if errors:
            raise ValueError("модуль невалиден: " + "; ".join(errors))
        state = {
            "character": character,
            "module": module,
            "location": module["campaign"]["start_location"],
            "turn": {"number": 1, "actions": 1, "bonus": 1, "attacks_left": 0},
            "quests": {qid: {"stage_index": 0, "flags": {}} for qid in module.get("quests", {})},
        }
        cid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._conn() as c:
            c.execute(
                "INSERT INTO campaigns VALUES (?,?,?,?,?)",
                (cid, name, now, now, json.dumps(state, ensure_ascii=False)),
            )
        return cid

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = c.execute("SELECT id, name, updated_at FROM campaigns ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]

    def load(self, cid: str) -> dict[str, Any]:
        with self._conn() as c:
            row = c.execute("SELECT state FROM campaigns WHERE id=?", (cid,)).fetchone()
        if not row:
            raise KeyError(f"campaign {cid} not found")
        return json.loads(row["state"])

    def save(self, cid: str, state: dict[str, Any]) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE campaigns SET state=?, updated_at=? WHERE id=?",
                (json.dumps(state, ensure_ascii=False), time.time(), cid),
            )

    # --- события (память) ---
    def add_event(self, cid: str, kind: str, payload: dict[str, Any]) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO events (campaign_id, ts, kind, payload) VALUES (?,?,?,?)",
                (cid, time.time(), kind, json.dumps(payload, ensure_ascii=False)),
            )

    def events(self, cid: str, limit: int = 50, kind: str | None = None) -> list[dict[str, Any]]:
        q = "SELECT id, ts, kind, payload FROM events WHERE campaign_id=?"
        args: list[Any] = [cid]
        if kind:
            q += " AND kind=?"
            args.append(kind)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._conn() as c:
            rows = c.execute(q, args).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in reversed(rows)]

    def count_events(self, cid: str, kind: str | None = None) -> int:
        """Число событий кампании (опционально по kind). Нужно для триггера летописи."""
        q = "SELECT COUNT(*) FROM events WHERE campaign_id=?"
        args: list[Any] = [cid]
        if kind:
            q += " AND kind=?"
            args.append(kind)
        with self._conn() as c:
            return int(c.execute(q, args).fetchone()[0])
