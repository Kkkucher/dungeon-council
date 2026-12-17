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

from . import content
from .config import settings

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

    # ---------- кампании ----------
    def create_campaign(self, name: str, character_file: str = "bram_fighter.json",
                        location_file: str = "drunken_goose.json", *, hero_id: str | None = None,
                        scenario_id: str | None = None, mode: str = "multi") -> str:
        character = content.hero(hero_id) if hero_id else content.hero_by_file(character_file)
        world = content.scenario(scenario_id) if scenario_id else content.scenario_by_file(location_file)
        return self.create_campaign_from(name, character, world, mode=mode)

    def create_campaign_from(self, name: str, character: dict[str, Any], world: dict[str, Any],
                             mode: str = "multi") -> str:
        state = {
            "version": 2,
            "character": character,
            "world": world,
            "location": world["start"],
            "turn": {"number": 1, "actions": 1, "bonus": 1, "attacks_left": 0},
            "visited": [world["start"]],
            "progress": {"started_at": time.time()},
            "quests": {qid: {"stage_index": 0, "flags": {}} for qid in world.get("quests", {})},
            "meta": {"hero_id": character["id"], "scenario_id": world["id"], "mode": mode},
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
            rows = c.execute("SELECT id, name, created_at, updated_at, state FROM campaigns "
                             "ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            st = json.loads(r["state"])
            ch = st.get("character", {})
            loc = st.get("location", "")
            world = st.get("world", {})
            out.append({
                "id": r["id"], "name": r["name"], "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "turn": st.get("turn", {}).get("number", 1),
                "hero": {"id": ch.get("id"), "name": ch.get("name"), "class": ch.get("class"),
                         "level": ch.get("level"), "hp": ch.get("hp")},
                "scenario": {"id": world.get("id"), "title": world.get("title")},
                "location": {"id": loc, "title": world.get("locations", {}).get(loc, {}).get("title", loc)},
                "mode": st.get("meta", {}).get("mode", "multi"),
            })
        return out

    def campaign_name(self, cid: str) -> str:
        with self._conn() as c:
            row = c.execute("SELECT name FROM campaigns WHERE id=?", (cid,)).fetchone()
        if not row:
            raise KeyError(f"campaign {cid} not found")
        return row["name"]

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

    def delete_campaign(self, cid: str) -> bool:
        with self._conn() as c:
            c.execute("DELETE FROM events WHERE campaign_id=?", (cid,))
            cur = c.execute("DELETE FROM campaigns WHERE id=?", (cid,))
        return cur.rowcount > 0

    # ---------- события (память) ----------
    def add_event(self, cid: str, kind: str, payload: dict[str, Any]) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO events (campaign_id, ts, kind, payload) VALUES (?,?,?,?)",
                (cid, time.time(), kind, json.dumps(payload, ensure_ascii=False)),
            )

    def events(self, cid: str, limit: int = 50, kind: str | None = None,
               kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        q = "SELECT id, ts, kind, payload FROM events WHERE campaign_id=?"
        args: list[Any] = [cid]
        if kind:
            q += " AND kind=?"
            args.append(kind)
        if kinds:
            q += " AND kind IN (" + ",".join("?" * len(kinds)) + ")"
            args.extend(kinds)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._conn() as c:
            rows = c.execute(q, args).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in reversed(rows)]

    def journal(self, cid: str, limit: int = 300) -> list[dict[str, Any]]:
        return self.events(cid, limit=limit, kinds=("tool", "turn"))