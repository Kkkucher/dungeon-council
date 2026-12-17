"""Каталог спрайтов и RAG по нему для агента-Художника.

У каждой фигурки в `data/sprites/*.json` есть описание (название + теги). Описания один раз превращаются в
эмбеддинги (кэш в `var/sprites/`), на каждую сцену эмбеддится только запрос (описание локации, враги,
пожелания) и по косинусу берутся топ-k фигурок — только они уходят модели в промпт и enum инструментов.
Нет эмбеддера или он упал — тот же отбор по BM25. Векторной БД нет: десятки–сотни векторов живут в памяти.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from .config import DATA, ROOT
from .rules import tokenize

log = logging.getLogger("dc.sprites")
CACHE_DIR = ROOT / "var" / "sprites"
HYBRID_BM25 = 0.25  # вес лексического совпадения в гибридном поиске


@dataclass(frozen=True)
class Sprite:
    id: str
    kind: str  # floor | wall | exit | object | creature
    tiles: tuple[tuple[int, ...], ...]
    name: str
    tags: str

    @property
    def tile(self) -> int:
        return self.tiles[0][0]

    @property
    def w(self) -> int:
        return len(self.tiles[0])

    @property
    def h(self) -> int:
        return len(self.tiles)

    @property
    def text(self) -> str:
        size = f" Размер {self.w}×{self.h} клетки." if self.w * self.h > 1 else ""
        return f"{self.name}. {self.tags}.{size}"


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Sprite]:
    out: dict[str, Sprite] = {}
    for path in sorted((DATA / "sprites").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for s in data["sprites"]:
            out[s["id"]] = Sprite(s["id"], s["kind"], tuple(tuple(r) for r in s["tiles"]), s["name"], s["tags"])
    return out


def by_kind(kind: str) -> dict[str, Sprite]:
    return {k: s for k, s in load_catalog().items() if s.kind == kind}


class Embedder(Protocol):
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class SpriteIndex:
    def __init__(self, embedder: Embedder | None = None):
        self.embedder = embedder
        self.sprites = list(load_catalog().values())
        self.vectors: dict[str, list[float]] | None = None
        self.mode = "bm25"
        toks = [tokenize(s.text) for s in self.sprites]
        self._tf = [Counter(t) for t in toks]
        self._len = [len(t) for t in toks]
        self._avg = sum(self._len) / max(1, len(toks))
        df: Counter[str] = Counter()
        for t in toks:
            df.update(set(t))
        n = len(toks)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    # --- векторы описаний: считаются один раз, кэш на диске по имени модели и хэшу текста ---
    def _cache_path(self) -> Path:
        slug = "".join(c if c.isalnum() else "_" for c in getattr(self.embedder, "name", "embed"))
        return CACHE_DIR / f"{slug}.json"

    async def ensure(self) -> None:
        if self.embedder is None or self.vectors is not None:
            return
        path = self._cache_path()
        try:
            cache: dict[str, list[float]] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        keys = {s.id: hashlib.sha1(s.text.encode()).hexdigest()[:16] for s in self.sprites}
        missing = [s for s in self.sprites if keys[s.id] not in cache]
        for i in range(0, len(missing), 64):
            batch = missing[i:i + 64]
            vecs = await self.embedder.embed([s.text for s in batch])
            for s, v in zip(batch, vecs, strict=True):
                cache[keys[s.id]] = v
        if missing:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cache), encoding="utf-8")
            log.info("sprite_vectors embedded=%d model=%s", len(missing), self.embedder.name)
        self.vectors = {s.id: _norm(cache[keys[s.id]]) for s in self.sprites}

    def _bm25(self, query: str) -> dict[str, float]:
        q = tokenize(query)
        k1, b = 1.5, 0.75
        out = {}
        for i, s in enumerate(self.sprites):
            tf, dl = self._tf[i], self._len[i]
            out[s.id] = sum(self._idf.get(t, 0) * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / self._avg))
                            for t in q if t in tf)
        return out

    async def scores(self, query: str) -> dict[str, float]:
        if self.embedder is not None:
            try:
                await self.ensure()
                qv = _norm((await self.embedder.embed([query]))[0])
                self.mode = f"vector:{self.embedder.name}"
                assert self.vectors is not None
                vec = {sid: sum(a * b for a, b in zip(qv, v, strict=True)) for sid, v in self.vectors.items()}
                # гибрид: косинус + нормированный BM25 — точные слова из описания («бочки», «люк») не теряются
                bm = self._bm25(query)
                top = max(bm.values(), default=0) or 1.0
                return {sid: vec[sid] + HYBRID_BM25 * bm.get(sid, 0) / top for sid in vec}
            except Exception as e:  # noqa: BLE001 — эмбеддер не обязателен, падаем на BM25
                log.warning("sprite_rag_vector_failed: %s", e)
        self.mode = "bm25"
        return self._bm25(query)

    async def select(self, query: str, kinds: set[str], k: int) -> list[Sprite]:
        sc = await self.scores(query)
        pool = [s for s in self.sprites if s.kind in kinds]
        pool.sort(key=lambda s: sc.get(s.id, 0.0), reverse=True)
        return pool[:k]


def describe_selection(sprites: list[Sprite]) -> str:
    return "\n".join(f"- {s.id}: {s.name}" + (f" ({s.w}×{s.h})" if s.w * s.h > 1 else "") for s in sprites)


def scene_query(brief: dict[str, Any], wish: str = "") -> str:
    parts = [brief.get("title", ""), brief.get("description", ""), brief.get("ambient") or "", brief.get("kind") or "",
             " ".join(e["name"] for e in brief.get("enemies", [])), " ".join(brief.get("npcs", [])),
             " ".join(brief.get("loot", [])), wish]
    return " ".join(p for p in parts if p)
