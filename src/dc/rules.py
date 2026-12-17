"""Справочник правил: разбор markdown на цитируемые блоки + BM25-поиск (без внешних зависимостей).

Эмбеддинги (bge-m3 через Ollama) — в бэклоге; для ~30 блоков лексического поиска достаточно.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .config import DATA

BLOCK_RE = re.compile(r"^## \[([a-z0-9.\-]+)\] (.+)$", re.MULTILINE)
TOKEN_RE = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    text: str


def _stem(tok: str) -> str:
    tok = tok.lower().replace("ё", "е")
    return tok[:5] if len(tok) > 5 else tok


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in TOKEN_RE.findall(text)]


@lru_cache(maxsize=1)
def load_rules() -> dict[str, Rule]:
    rules: dict[str, Rule] = {}
    for path in sorted((DATA / "rules").glob("*.md")):
        src = path.read_text(encoding="utf-8")
        matches = list(BLOCK_RE.finditer(src))
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(src)
            rules[m.group(1)] = Rule(m.group(1), m.group(2).strip(), src[m.end():end].strip())
    return rules


class RuleIndex:
    def __init__(self) -> None:
        self.rules = list(load_rules().values())
        self.docs = [tokenize(f"{r.title} {r.title} {r.text}") for r in self.rules]
        self.avgdl = sum(map(len, self.docs)) / max(1, len(self.docs))
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]

    def search(self, query: str, k: int = 4) -> list[Rule]:
        q = tokenize(query)
        k1, b = 1.5, 0.75
        scores = []
        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            s = sum(
                self.idf.get(t, 0) * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / self.avgdl))
                for t in q if t in tf
            )
            scores.append((s, i))
        scores.sort(reverse=True)
        return [self.rules[i] for s, i in scores[:k] if s > 0]


@lru_cache(maxsize=1)
def index() -> RuleIndex:
    return RuleIndex()


def get(rule_id: str) -> Rule | None:
    return load_rules().get(rule_id)


# ---------- единый корпус для RAG (правила + бестиарий + заклинания + предметы + локации) ----------
@dataclass(frozen=True)
class Doc:
    source: str
    id: str
    title: str
    text: str


def _monster_text(m) -> str:
    parts = [f"Монстр {m.name}: КД {m.ac}, хиты {m.hp}, атака +{m.attack_bonus} ({m.damage})"]
    if m.xp:
        parts.append(f"опыт {m.xp}")
    if m.notes:
        parts.append(m.notes)
    return "; ".join(parts)


def _spell_text(s) -> str:
    parts = [f"Заклинание {s.name} ({s.level} уровень)"]
    if s.damage:
        parts.append(f"урон {s.damage}")
    if s.heal:
        parts.append(f"лечение {s.heal}")
    if s.notes:
        parts.append(s.notes)
    return "; ".join(parts)


def _item_text(it) -> str:
    parts = [f"Предмет {it.name}"]
    if it.description:
        parts.append(it.description)
    if it.dice:
        parts.append(f"кость {it.dice}")
    return "; ".join(parts)


@lru_cache(maxsize=1)
def load_docs() -> tuple[Doc, ...]:
    """Единый корпус RAG: правила, бестиарий, заклинания, предметы, локации сценариев."""
    from . import content

    docs: list[Doc] = [Doc("rules", r.id, r.title, r.text) for r in load_rules().values()]
    for mid, m in content.monsters().items():
        docs.append(Doc("bestiary", f"bestiary/{mid}", m.name, _monster_text(m)))
    for name, s in content.spells().items():
        docs.append(Doc("spells", f"spells/{name}", s.name, _spell_text(s)))
    for name, it in content.items().items():
        docs.append(Doc("items", f"items/{name}", it.name, _item_text(it)))
    for sid, sc in content.scenarios().items():
        for lid, loc in sc.locations.items():
            text = f"Локация {loc.title}: {loc.description}"
            if loc.exits:
                text += f" Выходы: {', '.join(loc.exits)}"
            docs.append(Doc("locations", f"locations/{sid}/{lid}", loc.title, text))
    return tuple(docs)


class DocIndex:
    def __init__(self) -> None:
        self.docs = list(load_docs())
        self.tokens = [tokenize(f"{d.title} {d.title} {d.text}") for d in self.docs]
        self.avgdl = sum(map(len, self.tokens)) / max(1, len(self.tokens))
        df: Counter[str] = Counter()
        for t in self.tokens:
            df.update(set(t))
        n = len(self.tokens)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(t) for t in self.tokens]

    def search(self, query: str, k: int = 4) -> list[Doc]:
        q = tokenize(query)
        k1, b = 1.5, 0.75
        scores = []
        for i, tf in enumerate(self.tf):
            dl = len(self.tokens[i])
            s = sum(
                self.idf.get(t, 0) * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / self.avgdl))
                for t in q if t in tf
            )
            scores.append((s, i))
        scores.sort(reverse=True)
        return [self.docs[i] for s, i in scores[:k] if s > 0]


@lru_cache(maxsize=1)
def doc_index() -> DocIndex:
    return DocIndex()


def doc_count() -> int:
    return len(load_docs())
