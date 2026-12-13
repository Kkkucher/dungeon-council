"""Реестр контента: герои, сценарии, монстры, предметы, заклинания.

Всё читается из data/*.json. Файлы — источник истины для UI, движка и eval.
`lru_cache` даёт дешёвое чтение; для тестов есть `reload()`.
"""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import DATA
from .models import Enemy, Hero, Item, Scenario, SpellInfo

CR_XP = {"0": 10, "1/8": 25, "1/4": 50, "1/2": 100, "1": 200, "2": 450, "3": 700, "4": 1100, "5": 1800}

# Пороги встреч SRD 5.1 (DMG): уровень -> (easy, medium, hard, deadly) на одного персонажа.
XP_THRESHOLDS: dict[int, tuple[int, int, int, int]] = {
    1: (25, 50, 75, 100),
    2: (50, 100, 150, 200),
    3: (75, 150, 225, 400),
    4: (125, 250, 375, 500),
    5: (250, 500, 750, 1100),
}


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def heroes() -> dict[str, Hero]:
    out: dict[str, Hero] = {}
    for path in sorted((DATA / "characters").glob("*.json")):
        hero = Hero.model_validate(_read_json(path))
        out[hero.id] = hero
    return out


@lru_cache(maxsize=1)
def scenarios() -> dict[str, Scenario]:
    out: dict[str, Scenario] = {}
    for path in sorted((DATA / "locations").glob("*.json")):
        sc = Scenario.model_validate(_read_json(path))
        out[sc.id] = sc
    return out


@lru_cache(maxsize=1)
def monsters() -> dict[str, Enemy]:
    out: dict[str, Enemy] = {}
    path = DATA / "bestiary" / "monsters.json"
    if not path.exists():
        return out
    raw = _read_json(path)
    rows = raw.values() if isinstance(raw, dict) else raw
    for row in rows:
        enemy = Enemy.model_validate(row)
        out[enemy.id] = enemy
    return out


@lru_cache(maxsize=1)
def items() -> dict[str, Item]:
    path = DATA / "items" / "items.json"
    if not path.exists():
        return {}
    raw = _read_json(path)
    rows = raw.values() if isinstance(raw, dict) else raw
    return {i.name: i for i in (Item.model_validate(r) for r in rows)}


@lru_cache(maxsize=1)
def spells() -> dict[str, SpellInfo]:
    path = DATA / "spells" / "spells.json"
    if not path.exists():
        return {}
    raw = _read_json(path)
    rows = raw.values() if isinstance(raw, dict) else raw
    return {s.name: s for s in (SpellInfo.model_validate(r) for r in rows)}


def reload() -> None:
    for fn in (heroes, scenarios, monsters, items, spells):
        fn.cache_clear()


# ---------- доступ ----------
def hero(hero_id: str) -> dict[str, Any]:
    if hero_id not in heroes():
        raise KeyError(f"герой {hero_id!r} не найден")
    return deepcopy(heroes()[hero_id].model_dump(by_alias=True))


def scenario(scenario_id: str) -> dict[str, Any]:
    if scenario_id not in scenarios():
        raise KeyError(f"сценарий {scenario_id!r} не найден")
    return deepcopy(scenarios()[scenario_id].model_dump())


def scenario_by_file(filename: str) -> dict[str, Any]:
    """Обратная совместимость: старые вызовы могут передавать имя файла."""
    stem = Path(filename).stem
    for sc in scenarios().values():
        if stem in (sc.id,):
            return scenario(sc.id)
    for path in (DATA / "locations").glob("*.json"):
        if path.stem == stem:
            return deepcopy(Scenario.model_validate(_read_json(path)).model_dump())
    raise KeyError(f"сценарий {filename!r} не найден")


def hero_by_file(filename: str) -> dict[str, Any]:
    stem = Path(filename).stem
    for h in heroes().values():
        if stem in (h.id,):
            return deepcopy(h.model_dump(by_alias=True))
    for path in (DATA / "characters").glob("*.json"):
        if path.stem == stem:
            return Hero.model_validate(_read_json(path)).model_dump(by_alias=True)
    raise KeyError(f"герой {filename!r} не найден")


# ---------- каталог для UI ----------
def hero_card(hero_id: str) -> dict[str, Any]:
    h = heroes()[hero_id]
    return {
        "id": h.id,
        "name": h.name,
        "class": h.class_,
        "level": h.level,
        "background": h.background,
        "goal": h.goal,
        "portrait": h.portrait,
        "difficulties": h.difficulties,
        "ac": h.ac,
        "hp": h.hp.model_dump(),
        "abilities": h.abilities,
        "features": list(h.features) + list(h.passives),
        "spells": h.spells.known,
    }


def encounter_xp(sc: Scenario, location_id: str) -> int:
    loc = sc.locations[location_id]
    return sum(e.xp for e in loc.enemies if e.hostile)


def difficulty_for(sc: Scenario, level: int) -> str:
    """Оценка сложности сценария для героя данного уровня по худшей встрече."""
    worst = max((encounter_xp(sc, lid) for lid in sc.locations), default=0)
    easy, medium, hard, _deadly = XP_THRESHOLDS.get(min(5, max(1, level)), (25, 50, 75, 100))
    if worst <= easy:
        return "легко"
    if worst <= medium:
        return "средне"
    if worst <= hard:
        return "тяжело"
    return "смертельно"


def scenario_card(scenario_id: str) -> dict[str, Any]:
    sc = scenarios()[scenario_id]
    return {
        "id": sc.id,
        "title": sc.title,
        "subtitle": sc.subtitle,
        "goal": sc.goal,
        "intro": sc.intro,
        "order": sc.order,
        "difficulty_note": sc.difficulty_note,
        "recommended": sc.recommended,
        "locations": len(sc.locations),
        "start": sc.start,
        "difficulty": {h.id: difficulty_for(sc, h.level) for h in heroes().values()},
        "encounters": [
            {"location": lid, "title": sc.locations[lid].title, "xp": encounter_xp(sc, lid)}
            for lid in sc.locations
            if encounter_xp(sc, lid) > 0
        ],
    }


def catalog() -> dict[str, Any]:
    hs = sorted(heroes().values(), key=lambda h: h.order)
    scs = sorted(scenarios().values(), key=lambda s: s.order)
    return {
        "heroes": [hero_card(h.id) for h in hs],
        "scenarios": [scenario_card(s.id) for s in scs],
        "modes": [
            {"id": "multi", "title": "Арбитр + Рассказчик", "note": "две роли, проверка правил"},
            {"id": "single", "title": "Один агент", "note": "бейзлайн для сравнения"},
        ],
    }


def validate_all() -> list[str]:
    """Проверка контента для тестов: все ссылки, id правил, оружие, инвентарь, заклинания."""
    from .rules import get as get_rule

    problems: list[str] = []
    hero_ids = set(heroes())
    spell_ids = set(spells())
    for h in heroes().values():
        for name in h.spells.known:
            if name not in spell_ids:
                problems.append(f"герой {h.id}: заклинание {name!r} нет в spells.json")
        for f in list(h.features) + list(h.passives):
            if get_rule(f"features.{f.replace('_', '-')}") is None and f not in ("sneak_attack",):
                problems.append(f"герой {h.id}: умение {f!r} без блока правил")
        for w in h.weapons.values():
            if w.item and w.item not in h.inventory:
                problems.append(f"герой {h.id}: оружие ссылается на {w.item!r} вне инвентаря")
    for sc in scenarios().values():
        for lid, loc in sc.locations.items():
            for e in loc.enemies:
                if e.xp > 0:
                    continue
                problems.append(f"сценарий {sc.id}/{lid}: у врага {e.id} не задан xp (баланс)")
            for item in loc.loot:
                if item not in ("золотые монеты",) and item not in _all_item_names():
                    problems.append(f"сценарий {sc.id}/{lid}: добыча {item!r} не описана в items.json")
            for e in loc.enemies:
                for item in e.loot:
                    if item not in ("золотые монеты",) and item not in _all_item_names():
                        problems.append(f"сценарий {sc.id}/{lid}/{e.id}: лут {item!r} не описан")
        for rec in sc.recommended:
            if rec not in hero_ids:
                problems.append(f"сценарий {sc.id}: рекомендован неизвестный герой {rec!r}")
    for name, s in spells().items():
        if get_rule(s.rule) is None:
            problems.append(f"заклинание {name!r}: нет блока правил {s.rule!r}")
    for item in items().values():
        if item.kind == "quest":
            continue
    return problems


def _all_item_names() -> set[str]:
    names = set(items())
    for sc in scenarios().values():
        for loc in sc.locations.values():
            names.update(loc.loot)
    return names


def spell(name: str) -> SpellInfo | None:
    return spells().get(name.strip().lower())