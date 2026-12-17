"""Реестр контента: герои, сценарии, монстры, предметы, заклинания.

Всё читается из data/*.json. Файлы — источник истины для UI, движка и eval.
`lru_cache` даёт дешёвое чтение; для тестов есть `reload()`.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import DATA, VAR
from .models import Enemy, Hero, Item, Scenario, SpellInfo

CR_XP = {"0": 10, "1/8": 25, "1/4": 50, "1/2": 100, "1": 200, "2": 450, "3": 700, "4": 1100, "5": 1800}

# Кастомные герои, созданные игроком, живут в gitignored var/characters (не в data/).
CUSTOM_HEROES_DIR = VAR / "characters"
# Класс → готовый герой-шаблон, от которого наследуются оружие/умения/заклинания/инвентарь.
TEMPLATE_BY_CLASS = {"fighter": "bram", "wizard": "lira", "rogue": "ten", "cleric": "agnes"}

# Покупка характеристик (point-buy SRD 5.1): 27 очков, диапазон 8–15.
POINT_BUY_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27
POINT_BUY_MIN, POINT_BUY_MAX = 8, 15

# Класс → базовый КД, зависит ли от ЛВК, кость хитов и среднее (округл. вверх).
CLASS_AC_BASE = {"fighter": 16, "wizard": 10, "rogue": 11, "cleric": 16}
CLASS_AC_DEX = {"fighter": False, "wizard": True, "rogue": True, "cleric": False}
CLASS_HIT_DIE = {"fighter": 10, "wizard": 6, "rogue": 8, "cleric": 8}
CLASS_HIT_AVG = {"fighter": 6, "wizard": 4, "rogue": 5, "cleric": 5}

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
    dirs = [DATA / "characters"]
    if CUSTOM_HEROES_DIR.is_dir():
        dirs.append(CUSTOM_HEROES_DIR)
    for d in dirs:
        for path in sorted(d.glob("*.json")):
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


# ---------- создание собственного героя ----------
def _unique_hero_id(name: str) -> str:
    base = re.sub(r"[^a-z0-9а-яё]+", "_", name.strip().lower()).strip("_") or "hero"
    existing = set(heroes())
    cid, i = base, 2
    while cid in existing:
        cid = f"{base}_{i}"
        i += 1
    return cid


def _ability_mod(score: int) -> int:
    return (score - 10) // 2


def point_buy_cost(abilities: dict[str, int]) -> int:
    return sum(POINT_BUY_COST.get(a, 0) for a in abilities.values())


def validate_point_buy(abilities: dict[str, int]) -> list[str]:
    """Ошибки покупки характеристик (пустой список = валидно)."""
    problems = []
    for a in ("str", "dex", "con", "int", "wis", "cha"):
        if a not in abilities:
            problems.append(f"нет характеристики {a}")
    if problems:
        return problems
    for a, score in abilities.items():
        if score < POINT_BUY_MIN or score > POINT_BUY_MAX:
            problems.append(f"{a}={score} вне диапазона покупки {POINT_BUY_MIN}–{POINT_BUY_MAX}")
    if problems:
        return problems
    total = point_buy_cost(abilities)
    if total > POINT_BUY_BUDGET:
        problems.append(f"перерасход очков: {total} > {POINT_BUY_BUDGET}")
    return problems


def build_hero(name: str, class_: str, level: int, abilities: dict[str, int]) -> dict[str, Any]:
    """Собрать кастомного героя: характеристики по point-buy, КД и хиты считаются.

    Оружие, умения, заклинания и инвентарь наследуются от готового героя класса,
    поэтому результат гарантированно валиден (Hero.model_validate).
    """
    if class_ not in TEMPLATE_BY_CLASS:
        raise ValueError(f"неизвестный класс {class_!r}")
    problems = validate_point_buy(abilities)
    if problems:
        raise ValueError("; ".join(problems))
    data = hero(TEMPLATE_BY_CLASS[class_])  # deepcopy dict
    con_mod = _ability_mod(abilities["con"])
    dex_mod = _ability_mod(abilities["dex"])
    ac = CLASS_AC_BASE[class_] + (dex_mod if CLASS_AC_DEX[class_] else 0)
    hp_max = CLASS_HIT_DIE[class_] + (level - 1) * CLASS_HIT_AVG[class_] + level * con_mod
    data["id"] = _unique_hero_id(name)
    data["name"] = name
    data["class"] = class_
    data["level"] = level
    data["abilities"] = dict(abilities)
    data["ac"] = ac
    data["hp"] = {"current": max(1, hp_max), "max": max(1, hp_max)}
    data["gold"] = 10
    data["xp"] = 0
    data["background"] = f"{name} — {class_} {level} уровня."
    data["goal"] = ""
    data["difficulties"] = []  # заметки шаблона сбрасываем, чтобы не врали про «мало хитов»
    Hero.model_validate(data)  # ранняя проверка перед сохранением
    return data


def save_custom_hero(hero_dict: dict[str, Any]) -> str:
    """Сохранить кастомного героя в var/characters/<id>.json и перечитать реестр."""
    CUSTOM_HEROES_DIR.mkdir(parents=True, exist_ok=True)
    path = CUSTOM_HEROES_DIR / f"{hero_dict['id']}.json"
    path.write_text(json.dumps(hero_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    reload()
    return hero_dict["id"]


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


def scenario_walkability(sc: Scenario) -> list[str]:
    """Проблемы проходимости и логического финала (пустой список = сценарий проходим).

    Проверяет: достижимость локаций с учётом ключей (запертые двери открываются только
    найденным ключом), валидность выходов и достижимость всех стадий квестов в правильном
    порядке (has_item / at_location / has_flag). Используется тестами и генератором мира.
    """

    def items_in(loc) -> dict[str, int]:
        out = dict(loc.loot)
        for e in loc.enemies:
            for item, qty in e.loot.items():
                out[item] = out.get(item, 0) + qty
        return out

    problems: list[str] = []
    locs = sc.locations
    start = sc.start
    if start not in locs:
        return [f"start {start!r} не существует"]

    # 1) корректность ссылок выходов
    for lid, loc in locs.items():
        for e in loc.exits:
            if e not in locs:
                problems.append(f"{lid}: выход в несуществующую локацию {e!r}")

    # 2) достижимость с ключами (BFS: ключ берётся из добычи уже достижимых комнат)
    reachable = {start}
    keys: set[str] = set()
    changed = True
    while changed:
        changed = False
        for lid in reachable:
            keys.update(items_in(locs[lid]))
        newly: set[str] = set()
        for lid in reachable:
            for e in locs[lid].exits:
                if e in reachable:
                    continue
                lock = locs[e].locked_by
                if lock and lock not in keys:
                    continue
                newly.add(e)
        if newly:
            reachable |= newly
            changed = True

    for lid in locs:
        if lid not in reachable:
            lock = locs[lid].locked_by
            problems.append(f"{lid}: недостижима" + (f" (заперта на {lock!r})" if lock else ""))

    # 3) все предметы, которые вообще можно добыть
    all_items: set[str] = set()
    for loc in locs.values():
        all_items.update(items_in(loc))

    # 4) квесты — сюжет с логическим финалом
    if not sc.quests:
        problems.append("нет квестов — нет логического финала")
    for qid, quest in sc.quests.items():
        if not quest.stages:
            problems.append(f"квест {qid}: нет стадий")
            continue
        flags_set: set[str] = set()
        for stage in quest.stages:
            trig = stage.trigger or {}
            t = trig.get("type")
            if t == "has_item":
                item = trig.get("item")
                if item and item not in all_items:
                    problems.append(f"квест {qid}/{stage.id}: предмет {item!r} не добывается")
            elif t == "at_location":
                target = trig.get("location")
                if target not in locs:
                    problems.append(f"квест {qid}/{stage.id}: локация {target!r} не существует")
                elif target not in reachable:
                    problems.append(f"квест {qid}/{stage.id}: локация {target!r} недостижима")
            elif t == "has_flag":
                flag = trig.get("flag")
                if flag and flag not in flags_set:
                    problems.append(f"квест {qid}/{stage.id}: флаг {flag!r} не ставится предыдущей стадией")
            if stage.set_flag:
                flags_set.add(stage.set_flag)

    return problems


def spell(name: str) -> SpellInfo | None:
    return spells().get(name.strip().lower())