"""Модуль (мир-данные): загрузка, листинг и валидация.

Модуль — это JSON-файл в `data/modules/<id>.json`, описывающий кампанию целиком:
`campaign` (мета и старт), `locations` (локации и выходы), `npcs`, `quests`, `scenes`.
Валидатор гарантирует достижимость всех локаций из стартовой и корректность ссылок
(npc → локация, квест → npc, сцена → локация/npc), чтобы мастер не вёл игрока в тупик.

Инвариант: мир = данные. Модуль не меняется движком — только читается как источник истины.
"""

from __future__ import annotations

import json
from typing import Any

from .config import DATA

MODULES_DIR = DATA / "modules"

REQUIRED_TOP = ("id", "title", "campaign", "locations")
TRIGGER_TYPES = ("has_item", "at_location", "has_flag")


def load_module(module_id: str) -> dict[str, Any]:
    """Загрузить модуль по id. Бросает FileNotFoundError, если модуля нет."""
    path = MODULES_DIR / f"{module_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"модуль {module_id!r} не найден")
    return json.loads(path.read_text(encoding="utf-8"))


def list_modules() -> list[dict[str, Any]]:
    """Список доступных модулей: id и title (для UI и API)."""
    out: list[dict[str, Any]] = []
    for path in sorted(MODULES_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out.append({"id": data.get("id", path.stem), "title": data.get("title", path.stem)})
    return out


def _reachable(locations: dict[str, Any], start: str) -> set[str]:
    seen = {start}
    stack = [start]
    while stack:
        cur = stack.pop()
        for exit_id in locations.get(cur, {}).get("exits", []):
            if exit_id in locations and exit_id not in seen:
                seen.add(exit_id)
                stack.append(exit_id)
    return seen


def validate_module(module: dict[str, Any]) -> list[str]:
    """Валидация схемы и достижимости. Возвращает список ошибок (пустой = модуль валиден)."""
    errors: list[str] = []
    for key in REQUIRED_TOP:
        if key not in module:
            errors.append(f"нет обязательного ключа {key!r}")
    if errors:
        return errors

    locations = module.get("locations") or {}
    campaign = module.get("campaign") or {}
    start = campaign.get("start_location")

    if not start:
        errors.append("campaign.start_location не задан")
    elif start not in locations:
        errors.append(f"стартовая локация {start!r} отсутствует в locations")

    for lid, loc in locations.items():
        exits = loc.get("exits") or []
        if not isinstance(exits, list):
            errors.append(f"локация {lid!r}: exits должен быть списком")
            continue
        for exit_id in exits:
            if exit_id not in locations:
                errors.append(f"локация {lid!r}: выход в несуществующую {exit_id!r}")

    if start and start in locations:
        unreachable = sorted(set(locations) - _reachable(locations, start))
        for lid in unreachable:
            errors.append(f"локация {lid!r} недостижима из стартовой {start!r}")

    npcs = module.get("npcs") or {}
    for nid, npc in npcs.items():
        loc = npc.get("location")
        if loc and loc not in locations:
            errors.append(f"npc {nid!r}: локация {loc!r} не найдена")

    for qid, quest in (module.get("quests") or {}).items():
        giver = quest.get("giver")
        if giver and giver not in npcs:
            errors.append(f"квест {qid!r}: npc {giver!r} не найден")
        for stage in quest.get("stages") or []:
            if not stage.get("objective"):
                errors.append(f"квест {qid!r}: стадия без objective")
            trigger = stage.get("trigger")
            if trigger is not None:
                t = trigger.get("type")
                if t not in TRIGGER_TYPES:
                    errors.append(f"квест {qid!r}: неизвестный тип триггера {t!r}")
                elif t == "has_item" and not trigger.get("item"):
                    errors.append(f"квест {qid!r}: триггер has_item без item")
                elif t == "at_location" and trigger.get("location") not in locations:
                    errors.append(f"квест {qid!r}: триггер at_location ссылается на несуществующую локацию")
                elif t == "has_flag" and not trigger.get("flag"):
                    errors.append(f"квест {qid!r}: триггер has_flag без flag")

    for sid, scene in (module.get("scenes") or {}).items():
        loc = scene.get("location")
        if loc and loc not in locations:
            errors.append(f"сцена {sid!r}: локация {loc!r} не найдена")
        for nid in scene.get("npc_ids") or []:
            if nid not in npcs:
                errors.append(f"сцена {sid!r}: npc {nid!r} не найден")

    return errors
