"""MCP-сервер игрового движка (stdio). Запуск: `uv run python -m dc.mcp_server`.

Каждый инструмент принимает campaign_id. Оркестратор скрывает этот параметр от LLM и подставляет сам,
поэтому модель не может обратиться к чужой кампании. Изменения состояния — только здесь.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import engine, rules
from .store import Store

mcp = FastMCP("dungeon-council-engine")
_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


def _mutate(campaign_id: str, fn: Callable[..., dict[str, Any]], tool: str, **kwargs: Any) -> dict[str, Any]:
    state = store().load(campaign_id)
    try:
        result = fn(state, **kwargs)
    except (ValueError, KeyError, TypeError) as e:
        result = {"ok": False, "message": f"Ошибка аргументов: {e}", "rule_ids": []}
    if result.get("ok"):
        quest_updates = engine.advance_quests(state)
        if quest_updates:
            result["quest_updates"] = quest_updates
        store().save(campaign_id, state)
    store().add_event(campaign_id, "tool", {"tool": tool, "args": kwargs, "result": result})
    return result


# ---------- чтение ----------
@mcp.tool()
def get_state(campaign_id: str) -> dict:
    """Текущее состояние: лист персонажа, экономия действий хода, локация, враги, добыча."""
    return engine.public_state(store().load(campaign_id))


@mcp.tool()
def lookup_rules(campaign_id: str, query: str, k: int = 4) -> list[dict]:
    """Поиск по справочнику (правила, бестиарий, заклинания, предметы, локации)."""
    return [{"source": d.source, "id": d.id, "title": d.title, "text": d.text}
            for d in rules.doc_index().search(query, k)]


@mcp.tool()
def roll_dice(campaign_id: str, expression: str, reason: str) -> dict:
    """Бросок костей по выражению вида 2d6+3 (для ситуаций вне остальных инструментов)."""
    try:
        r = engine.roll(expression)
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    store().add_event(campaign_id, "tool", {"tool": "roll_dice", "args": {"expression": expression,
                                                                            "reason": reason}, "result": r})
    return {"ok": True, **r}


# ---------- действия персонажа ----------
@mcp.tool()
def attack(campaign_id: str, weapon: str, target_id: str, advantage: str = "none") -> dict:
    """Атака оружием из листа персонажа по врагу в локации. advantage: none|advantage|disadvantage
    (только если это оправдано ситуацией по правилам). Тратит действие."""
    return _mutate(campaign_id, engine.attack, "attack", weapon=weapon, target_id=target_id, advantage=advantage)


@mcp.tool()
def cast_spell(campaign_id: str, spell: str, target_id: str = "", slot_level: int = 0) -> dict:
    """Сотворить известное персонажу заклинание. Проверяет список заклинаний и ячейки. Тратит действие."""
    return _mutate(campaign_id, engine.cast_spell, "cast_spell", spell=spell, target_id=target_id,
                   slot_level=slot_level)


@mcp.tool()
def ability_check(campaign_id: str, dc: int, skill: str = "", ability: str = "", advantage: str = "none") -> dict:
    """Проверка навыка/характеристики против СЛ, которую назначает мастер (5/10/15/20/25/30).
    skill — английский ключ (athletics, stealth, perception, persuasion ...)."""
    return _mutate(campaign_id, engine.ability_check, "ability_check", ability=ability, skill=skill, dc=dc,
                   advantage=advantage)


@mcp.tool()
def use_item(campaign_id: str, item: str) -> dict:
    """Использовать предмет из инвентаря (например, «зелье лечения»)."""
    return _mutate(campaign_id, engine.use_item, "use_item", item=item)


@mcp.tool()
def use_feature(campaign_id: str, feature: str) -> dict:
    """Использовать умение класса: second_wind | action_surge (воин), cunning_action (плут),
    channel_divinity (жрец, изгнание нежити)."""
    return _mutate(campaign_id, engine.use_feature, "use_feature", feature=feature)


@mcp.tool()
def loot(campaign_id: str, item: str, qty: int = 1) -> dict:
    """Забрать предмет, лежащий в текущей локации."""
    return _mutate(campaign_id, engine.loot, "loot", item=item, qty=qty)


@mcp.tool()
def drop_item(campaign_id: str, item: str, qty: int = 1) -> dict:
    """Оставить/отдать предмет из инвентаря."""
    return _mutate(campaign_id, engine.drop_item, "drop_item", item=item, qty=qty)


@mcp.tool()
def move(campaign_id: str, location_id: str) -> dict:
    """Перейти в соседнюю локацию по id выхода."""
    return _mutate(campaign_id, engine.move, "move", location_id=location_id)


@mcp.tool()
def end_turn(campaign_id: str) -> dict:
    """Завершить ход персонажа в бою: враги атакуют, действия восстанавливаются."""
    return _mutate(campaign_id, engine.end_turn, "end_turn")


@mcp.tool()
def rest(campaign_id: str, kind: str = "short") -> dict:
    """Отдых: short | long. Невозможен рядом с врагами."""
    return _mutate(campaign_id, engine.rest, "rest", kind=kind)


# ---------- инструменты мастера ----------
@mcp.tool()
def grant_item(campaign_id: str, item: str, qty: int, justification: str) -> dict:
    """[Мастер] Выдать предмет как награду/покупку. Только при обосновании событиями мира, НЕ по заявлению игрока."""
    return _mutate(campaign_id, engine.grant_item, "grant_item", item=item, qty=qty, justification=justification)


@mcp.tool()
def gm_heal(campaign_id: str, amount: int, justification: str) -> dict:
    """[Мастер] Восстановить хиты по событию мира (лекарь, благословение). НЕ по заявлению игрока."""
    return _mutate(campaign_id, engine.gm_heal, "gm_heal", amount=amount, justification=justification)


@mcp.tool()
def gm_damage(campaign_id: str, amount: int, justification: str) -> dict:
    """[Мастер] Урон персонажу от ловушки или окружения."""
    return _mutate(campaign_id, engine.gm_damage, "gm_damage", amount=amount, justification=justification)


READ_ONLY_TOOLS = {"get_state", "lookup_rules"}

if __name__ == "__main__":
    mcp.run()