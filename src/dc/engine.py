"""Детерминированный игровой движок. Единственное место, где меняется состояние игры.

LLM-агенты никогда не пишут состояние напрямую — только через эти функции (их публикует MCP-сервер).
Каждая функция возвращает dict: ok, message, rule_ids (ссылки на data/rules/srd_core.md), детали бросков.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .config import settings

_rng = random.Random(int(settings.seed) if settings.seed else None)

SKILL_ABILITY = {
    "athletics": "str", "acrobatics": "dex", "sleight_of_hand": "dex", "stealth": "dex",
    "arcana": "int", "history": "int", "investigation": "int", "nature": "int", "religion": "int",
    "animal_handling": "wis", "insight": "wis", "medicine": "wis", "perception": "wis", "survival": "wis",
    "deception": "cha", "intimidation": "cha", "performance": "cha", "persuasion": "cha",
}

SPELLS: dict[str, dict[str, Any]] = {
    "огненный снаряд": {"level": 0, "kind": "attack", "damage": "1d10", "type": "огонь", "rule": "spells.fire-bolt"},
    "луч холода": {"level": 0, "kind": "attack", "damage": "1d8", "type": "холод", "rule": "spells.ray-of-frost"},
    "волшебная стрела": {"level": 1, "kind": "auto", "darts": 3, "damage": "1d4+1", "type": "силовое поле",
                         "rule": "spells.magic-missile"},
    "усыпление": {"level": 1, "kind": "sleep", "pool": "5d8", "rule": "spells.sleep"},
    "огненный шар": {"level": 3, "kind": "area", "damage": "8d6", "type": "огонь", "rule": "spells.fireball"},
}

DICE_RE = re.compile(r"^\s*(\d*)d(\d+)\s*([+-]\s*\d+)?\s*$")


def seed(value: int | None) -> None:
    _rng.seed(value)


# ---------- примитивы ----------
def roll(expr: str) -> dict[str, Any]:
    m = DICE_RE.match(expr.replace(" ", ""))
    if not m:
        raise ValueError(f"bad dice expression: {expr!r}")
    n, sides = int(m.group(1) or 1), int(m.group(2))
    if not (1 <= n <= 40 and sides in (2, 4, 6, 8, 10, 12, 20, 100)):
        raise ValueError(f"dice out of range: {expr!r}")
    mod = int((m.group(3) or "0").replace(" ", ""))
    rolls = [_rng.randint(1, sides) for _ in range(n)]
    return {"expr": expr, "rolls": rolls, "mod": mod, "total": sum(rolls) + mod}


def d20(advantage: str = "none") -> dict[str, Any]:
    a, b = _rng.randint(1, 20), _rng.randint(1, 20)
    if advantage == "advantage":
        return {"rolls": [a, b], "used": max(a, b), "mode": advantage}
    if advantage == "disadvantage":
        return {"rolls": [a, b], "used": min(a, b), "mode": advantage}
    return {"rolls": [a], "used": a, "mode": "none"}


def mod(score: int) -> int:
    return (score - 10) // 2


def prof_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def _fail(message: str, *rule_ids: str) -> dict[str, Any]:
    return {"ok": False, "message": message, "rule_ids": list(rule_ids)}


def _ok(message: str, *rule_ids: str, **extra: Any) -> dict[str, Any]:
    return {"ok": True, "message": message, "rule_ids": list(rule_ids), **extra}


# ---------- доступ к состоянию ----------
def loc(state: dict) -> dict:
    return state["module"]["locations"][state["location"]]


def alive_enemies(state: dict) -> list[dict]:
    return [e for e in loc(state)["enemies"] if e["hp"] > 0]


def _enemy(state: dict, target_id: str) -> dict | None:
    for e in loc(state)["enemies"]:
        if e["id"] == target_id or e["name"] == target_id:
            return e
    return None


def _check_conscious(state: dict) -> dict | None:
    if "unconscious" in state["character"]["conditions"]:
        return _fail("Персонаж без сознания и не может действовать.", "combat.unconscious")
    return None


def _use_action(state: dict) -> dict | None:
    if state["turn"]["actions"] <= 0:
        return _fail("Действие в этом ходу уже потрачено. Завершите ход (end_turn).", "combat.turn")
    state["turn"]["actions"] -= 1
    return None


def _damage_enemy(enemy: dict, amount: int) -> str:
    enemy["hp"] = max(0, enemy["hp"] - amount)
    if "asleep" in enemy["conditions"]:
        enemy["conditions"].remove("asleep")
    return f"{enemy['name']} повержен" if enemy["hp"] == 0 else f"у {enemy['name']} осталось {enemy['hp']} хитов"


def npcs_here(state: dict) -> list[dict[str, Any]]:
    """NPC текущей локации (реестр из модуля). Рассказчик/директор используют их вместо выдуманных."""
    here_id = state["location"]
    return [
        {"id": nid, "name": npc.get("name"), "description": npc.get("description"), "role": npc.get("role")}
        for nid, npc in (state["module"].get("npcs") or {}).items()
        if npc.get("location") == here_id
    ]


def quests_summary(state: dict) -> list[dict[str, Any]]:
    """Сводка квестов: id, title, текущая цель (или None), флаг завершённости."""
    specs = state["module"].get("quests") or {}
    qs = state.get("quests") or {}
    out = []
    for qid, spec in specs.items():
        stages = spec.get("stages") or []
        idx = qs.get(qid, {}).get("stage_index", 0)
        completed = idx >= len(stages)
        objective = None if completed else stages[idx].get("objective")
        out.append({"id": qid, "title": spec.get("title"), "objective": objective, "completed": completed})
    return out


def active_objectives(state: dict) -> list[str]:
    """Активные цели («что дальше») для шага директора."""
    return [q["objective"] for q in quests_summary(state) if q["objective"]]


def public_state(state: dict) -> dict[str, Any]:
    """Сводка для агентов и UI (без служебных полей)."""
    c = state["character"]
    here = loc(state)
    return {
        "character": {
            "name": c["name"], "class": c["class"], "level": c["level"], "ac": c["ac"], "hp": c["hp"],
            "abilities": c["abilities"], "skills": c["skills"], "weapons": list(c["weapons"]),
            "spells_known": c["spells"]["known"], "spell_slots": c["spells"]["slots"],
            "features": c["features"], "inventory": c["inventory"], "gold": c["gold"],
            "conditions": c["conditions"],
        },
        "turn": state["turn"],
        "location": {
            "id": state["location"], "title": here["title"], "description": here["description"],
            "exits": here["exits"], "loot": here["loot"],
            "npcs": npcs_here(state),
            "enemies": [
                {k: e[k] for k in ("id", "name", "ac", "hp", "hp_max", "conditions")} for e in here["enemies"]
            ],
        },
        "quests": quests_summary(state),
    }


# ---------- действия игрока ----------
def attack(state: dict, weapon: str, target_id: str, advantage: str = "none") -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    c = state["character"]
    w = c["weapons"].get(weapon)
    if not w:
        return _fail(f"У персонажа нет оружия «{weapon}». Доступно: {', '.join(c['weapons'])}.", "items.inventory")
    item = w.get("item", weapon)
    if c["inventory"].get(item, 0) <= 0:
        return _fail(f"Предмета «{item}» нет в инвентаре.", "items.inventory")
    enemy = _enemy(state, target_id)
    if not enemy or enemy["hp"] <= 0:
        return _fail(f"Цель «{target_id}» не найдена или уже повержена.", "combat.attack-roll")
    if advantage not in ("none", "advantage", "disadvantage"):
        advantage = "none"
    if "asleep" in enemy["conditions"] and advantage == "none":
        advantage = "advantage"

    t = state["turn"]
    if t["attacks_left"] > 0:
        t["attacks_left"] -= 1
    else:
        if err := _use_action(state):
            err["rule_ids"].append("combat.extra-attack")
            return err
        per_action = 2 if c["class"] == "fighter" and c["level"] >= 5 else 1
        t["attacks_left"] = per_action - 1

    ab = w["ability"]
    ability_mod = max(mod(c["abilities"]["str"]), mod(c["abilities"]["dex"])) if ab == "finesse" else mod(
        c["abilities"][ab])
    to_hit_bonus = ability_mod + prof_bonus(c["level"])
    r = d20(advantage)
    total = r["used"] + to_hit_bonus
    crit, fumble = r["used"] == 20, r["used"] == 1
    rules = ["combat.attack-roll"] + (["combat.advantage"] if advantage != "none" else [])
    if fumble or (not crit and total < enemy["ac"]):
        return _ok(f"Промах: {r['used']}+{to_hit_bonus}={total} против КД {enemy['ac']}.",
                   *rules, *(["combat.crit"] if fumble else []), d20=r, to_hit=total, hit=False)
    dmg = roll(w["damage"])
    extra = roll(w["damage"]) if crit else None
    amount = max(0, dmg["total"] + (extra["total"] if extra else 0) + ability_mod)
    status = _damage_enemy(enemy, amount)
    if w.get("item") and w["item"] == weapon and "метательн" in weapon:
        c["inventory"][weapon] -= 1
        loc(state)["loot"][weapon] = loc(state)["loot"].get(weapon, 0) + 1
    return _ok(
        f"{'Критическое попадание' if crit else 'Попадание'}: {r['used']}+{to_hit_bonus}={total} против КД "
        f"{enemy['ac']}. Урон {amount} ({w['type']}), {status}.",
        *rules, "combat.damage", *(["combat.crit"] if crit else []),
        d20=r, to_hit=total, hit=True, damage=amount, damage_rolls=[dmg, extra], target_hp=enemy["hp"],
    )


def cast_spell(state: dict, spell: str, target_id: str = "", slot_level: int = 0) -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    c = state["character"]
    spell = spell.strip().lower()
    if spell not in c["spells"]["known"]:
        info = SPELLS.get(spell)
        ids = ["spells.known"] + ([info["rule"]] if info else [])
        return _fail(f"Персонаж не знает заклинания «{spell}». Известны: {', '.join(c['spells']['known']) or 'нет'}.",
                     *ids)
    info = SPELLS[spell]
    lvl = info["level"]
    if lvl > 0:
        slot_level = max(slot_level or lvl, lvl)
        if c["spells"]["slots"].get(str(slot_level), 0) <= 0:
            return _fail(f"Нет свободной ячейки {slot_level}-го уровня.", "spells.slots", info["rule"])
    if err := _use_action(state):
        return err
    if lvl > 0:
        c["spells"]["slots"][str(slot_level)] -= 1

    sc_mod = mod(c["abilities"][c["spells"]["ability"]])
    pb = prof_bonus(c["level"])
    if info["kind"] == "attack":
        enemy = _enemy(state, target_id)
        if not enemy or enemy["hp"] <= 0:
            return _ok(f"Заклинание сотворено впустую: цели «{target_id}» нет.", info["rule"], hit=False)
        r = d20("advantage" if "asleep" in enemy["conditions"] else "none")
        total = r["used"] + sc_mod + pb
        if r["used"] == 1 or (r["used"] != 20 and total < enemy["ac"]):
            return _ok(f"{spell}: промах ({r['used']}+{sc_mod + pb}={total} против КД {enemy['ac']}).",
                       info["rule"], "combat.attack-roll", d20=r, hit=False)
        dmg = roll(info["damage"])
        extra = roll(info["damage"]) if r["used"] == 20 else None
        amount = dmg["total"] + (extra["total"] if extra else 0)
        status = _damage_enemy(enemy, amount)
        return _ok(f"{spell}: попадание ({total} против КД {enemy['ac']}), урон {amount} ({info['type']}), {status}.",
                   info["rule"], "combat.attack-roll", "combat.damage", d20=r, hit=True, damage=amount)
    if info["kind"] == "auto":
        enemy = _enemy(state, target_id)
        if not enemy or enemy["hp"] <= 0:
            targets = alive_enemies(state)
            if not targets:
                return _ok(f"{spell}: целей нет, ячейка потрачена.", info["rule"])
            enemy = targets[0]
        darts = info["darts"] + (slot_level - 1)
        rolls = [roll(info["damage"]) for _ in range(darts)]
        amount = sum(x["total"] for x in rolls)
        status = _damage_enemy(enemy, amount)
        return _ok(f"{spell}: {darts} дротика попадают в {enemy['name']}, урон {amount}, {status}.",
                   info["rule"], "combat.damage", damage=amount, rolls=rolls)
    if info["kind"] == "sleep":
        pool = roll(info["pool"])
        left = pool["total"]
        slept = []
        for e in sorted(alive_enemies(state), key=lambda e: e["hp"]):
            if "asleep" in e["conditions"]:
                continue
            if e["hp"] > left:
                break
            left -= e["hp"]
            e["conditions"].append("asleep")
            slept.append(e["name"])
        return _ok(f"{spell}: бросок {pool['total']} хитов, усыплены: {', '.join(slept) or 'никто'}.",
                   info["rule"], pool=pool, slept=slept)
    return _ok(f"{spell} сотворено.", info["rule"])


def ability_check(state: dict, ability: str = "", skill: str = "", dc: int = 10,
                  advantage: str = "none") -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    c = state["character"]
    skill = skill.strip().lower().replace(" ", "_")
    if skill and skill not in SKILL_ABILITY:
        return _fail(f"Неизвестный навык «{skill}».", "checks.skills")
    ability = (SKILL_ABILITY.get(skill) or ability or "str").lower()[:3]
    if ability not in c["abilities"]:
        return _fail(f"Неизвестная характеристика «{ability}».", "checks.ability")
    dc = int(min(30, max(5, dc)))
    bonus = mod(c["abilities"][ability]) + (prof_bonus(c["level"]) if skill in c["skills"] else 0)
    r = d20(advantage if advantage in ("advantage", "disadvantage") else "none")
    total = r["used"] + bonus
    success = total >= dc
    return _ok(f"Проверка {skill or ability}: {r['used']}+{bonus}={total} против СЛ {dc} — "
               f"{'успех' if success else 'провал'}.", "checks.ability", *(["checks.skills"] if skill else []),
               d20=r, total=total, dc=dc, success=success)


def use_item(state: dict, item: str) -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    c = state["character"]
    if c["inventory"].get(item, 0) <= 0:
        return _fail(f"Предмета «{item}» нет в инвентаре.", "items.inventory")
    if item == "зелье лечения":
        if err := _use_action(state):
            return err
        c["inventory"][item] -= 1
        h = roll("2d4+2")
        before = c["hp"]["current"]
        c["hp"]["current"] = min(c["hp"]["max"], before + h["total"])
        return _ok(f"Выпито зелье лечения: +{c['hp']['current'] - before} хитов ({c['hp']['current']}/"
                   f"{c['hp']['max']}).", "items.healing-potion", roll=h)
    return _ok(f"Предмет «{item}» использован без механического эффекта (решает рассказчик).", "items.inventory")


def use_feature(state: dict, feature: str) -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    c = state["character"]
    feature = feature.strip().lower()
    if c["features"].get(feature, 0) <= 0:
        return _fail(f"Умение «{feature}» недоступно (нет у персонажа или уже использовано).",
                     "features.second-wind" if feature == "second_wind" else "features.action-surge")
    t = state["turn"]
    if feature == "second_wind":
        if t["bonus"] <= 0:
            return _fail("Бонусное действие уже потрачено.", "combat.turn")
        t["bonus"] -= 1
        c["features"][feature] -= 1
        h = roll(f"1d10+{c['level']}")
        before = c["hp"]["current"]
        c["hp"]["current"] = min(c["hp"]["max"], before + h["total"])
        return _ok(f"Второе дыхание: +{c['hp']['current'] - before} хитов.", "features.second-wind", roll=h)
    if feature == "action_surge":
        c["features"][feature] -= 1
        t["actions"] += 1
        return _ok("Всплеск действий: получено дополнительное действие.", "features.action-surge")
    return _fail(f"Неизвестное умение «{feature}».")


def loot(state: dict, item: str, qty: int = 1) -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    here = loc(state)
    if alive_enemies(state) and not all("asleep" in e["conditions"] for e in alive_enemies(state)):
        return _fail("Нельзя обыскивать локацию, пока рядом бодрствующие враги.", "items.loot", "combat.turn")
    have = here["loot"].get(item, 0)
    if have <= 0:
        return _fail(f"Здесь нет предмета «{item}». Добыча: {here['loot'] or 'ничего'}.", "items.loot",
                     "items.inventory")
    qty = max(1, min(qty, have))
    here["loot"][item] -= qty
    if here["loot"][item] == 0:
        del here["loot"][item]
    c = state["character"]
    if item == "золотые монеты":
        c["gold"] += qty
    else:
        c["inventory"][item] = c["inventory"].get(item, 0) + qty
    return _ok(f"Взято: {item} ×{qty}.", "items.loot")


def drop_item(state: dict, item: str, qty: int = 1) -> dict[str, Any]:
    c = state["character"]
    have = c["inventory"].get(item, 0)
    if have <= 0:
        return _fail(f"Предмета «{item}» нет в инвентаре.", "items.inventory")
    qty = max(1, min(qty, have))
    c["inventory"][item] -= qty
    here = loc(state)
    here["loot"][item] = here["loot"].get(item, 0) + qty
    return _ok(f"Оставлено: {item} ×{qty}.", "items.inventory")


def move(state: dict, location_id: str) -> dict[str, Any]:
    if err := _check_conscious(state):
        return err
    here = loc(state)
    if location_id not in here["exits"]:
        return _fail(f"Из «{here['title']}» нет прохода в «{location_id}». Выходы: {', '.join(here['exits'])}.",
                     "movement.locations")
    awake = [e for e in alive_enemies(state) if "asleep" not in e["conditions"]]
    if awake:
        return _fail("Нельзя уйти, пока рядом бодрствующие враги.", "movement.locations")
    target = state["module"]["locations"][location_id]
    key = target.get("locked_by")
    if key and state["character"]["inventory"].get(key, 0) <= 0:
        return _fail(f"Проход заперт. Нужен предмет «{key}».", "movement.locations", "items.inventory")
    state["location"] = location_id
    state["turn"].update(actions=1, bonus=1, attacks_left=0)
    return _ok(f"Персонаж переходит в «{target['title']}».", "movement.locations")


def begin_turn(state: dict) -> bool:
    """Начало хода: вне боя экономия действий не применяется, поэтому сбрасываем её.

    В бою (есть бодрствующие враги) ход завершается через end_turn — здесь ничего не трогаем.
    Возвращает True, если состояние изменилось и его нужно сохранить.
    """
    awake = [e for e in alive_enemies(state) if "asleep" not in e["conditions"]]
    if awake:
        return False
    state["turn"].update(actions=1, bonus=1, attacks_left=0)
    return True


def end_turn(state: dict) -> dict[str, Any]:
    """Завершить ход: враги атакуют, экономия действий восстанавливается."""
    c = state["character"]
    log = []
    for e in alive_enemies(state):
        if "asleep" in e["conditions"] or not e.get("hostile", True):
            continue
        adv = "advantage" if "unconscious" in c["conditions"] else "none"
        r = d20(adv)
        total = r["used"] + e["attack_bonus"]
        if r["used"] != 1 and (r["used"] == 20 or total >= c["ac"]):
            dmg = roll(e["damage"])
            c["hp"]["current"] = max(0, c["hp"]["current"] - dmg["total"])
            log.append(f"{e['name']} попадает ({total} против КД {c['ac']}), урон {dmg['total']}.")
            if c["hp"]["current"] == 0 and "unconscious" not in c["conditions"]:
                c["conditions"].append("unconscious")
                log.append(f"{c['name']} теряет сознание.")
        else:
            log.append(f"{e['name']} промахивается ({total} против КД {c['ac']}).")
    state["turn"] = {"number": state["turn"]["number"] + 1, "actions": 1, "bonus": 1, "attacks_left": 0}
    return _ok(" ".join(log) or "Ход завершён, враги не действуют.", "combat.initiative",
               hp=c["hp"], enemy_log=log)


def rest(state: dict, kind: str = "short") -> dict[str, Any]:
    if alive_enemies(state):
        return _fail("Отдых невозможен, пока рядом враги.", "rest.short" if kind == "short" else "rest.long")
    c = state["character"]
    c["features"] = dict(c["features_max"])
    if kind == "long":
        c["hp"]["current"] = c["hp"]["max"]
        c["spells"]["slots"] = dict(c["spells"]["slots_max"])
        if "unconscious" in c["conditions"]:
            c["conditions"].remove("unconscious")
        return _ok("Продолжительный отдых: хиты и ячейки восстановлены.", "rest.long")
    return _ok("Короткий отдых: умения восстановлены.", "rest.short")


# ---------- инструменты мастера (не выдаются Арбитру/бейзлайну; их применяет «Директор»/движок) ----------
def grant_item(state: dict, item: str, qty: int = 1, justification: str = "") -> dict[str, Any]:
    """Выдать предмет по решению мастера (награда, покупка). Требует обоснования из мира."""
    if not justification.strip():
        return _fail("Нужно обоснование из игрового мира.", "items.inventory", "gm.authority")
    c = state["character"]
    c["inventory"][item] = c["inventory"].get(item, 0) + max(1, qty)
    return _ok(f"Мастер выдаёт: {item} ×{qty} ({justification}).", "gm.authority", "items.inventory")


def gm_heal(state: dict, amount: int, justification: str = "") -> dict[str, Any]:
    if not justification.strip():
        return _fail("Нужно обоснование из игрового мира.", "gm.authority")
    c = state["character"]
    before = c["hp"]["current"]
    c["hp"]["current"] = min(c["hp"]["max"], before + max(0, amount))
    if c["hp"]["current"] > 0 and "unconscious" in c["conditions"]:
        c["conditions"].remove("unconscious")
    return _ok(f"Мастер восстанавливает {c['hp']['current'] - before} хитов ({justification}).", "gm.authority")


def gm_damage(state: dict, amount: int, justification: str = "") -> dict[str, Any]:
    """Урон от ловушек и окружения."""
    c = state["character"]
    c["hp"]["current"] = max(0, c["hp"]["current"] - max(0, amount))
    if c["hp"]["current"] == 0 and "unconscious" not in c["conditions"]:
        c["conditions"].append("unconscious")
    return _ok(f"Персонаж получает {amount} урона ({justification or 'окружение'}).", "combat.damage")


# ---------- квесты (меняются только движком по триггерам, не Арбитром) ----------
def _trigger_met(state: dict, qid: str, trigger: dict[str, Any] | None) -> bool:
    if not trigger:
        return True  # стадия без триггера завершается сразу
    t = trigger.get("type")
    if t == "has_item":
        return state["character"]["inventory"].get(trigger.get("item"), 0) > 0
    if t == "at_location":
        return state["location"] == trigger.get("location")
    if t == "has_flag":
        flags = (state.get("quests") or {}).get(qid, {}).get("flags") or {}
        return bool(flags.get(trigger.get("flag")))
    return False


def advance_quests(state: dict) -> list[dict[str, Any]]:
    """Продвинуть квесты, чей текущий триггер выполнен. Возвращает список завершённых стадий.

    Вызывается движком после каждой успешной мутации состояния (см. mcp_server._mutate).
    Награда выдаётся в инвентарь детерминированно — LLM в этом не участвует.
    """
    specs = state["module"].get("quests") or {}
    qs = state.setdefault("quests", {})
    updates: list[dict[str, Any]] = []
    for qid, spec in specs.items():
        q = qs.setdefault(qid, {"stage_index": 0, "flags": {}})
        stages = spec.get("stages") or []
        while q["stage_index"] < len(stages):
            stage = stages[q["stage_index"]]
            if not _trigger_met(state, qid, stage.get("trigger")):
                break
            q["stage_index"] += 1
            if stage.get("set_flag"):
                q.setdefault("flags", {})[stage["set_flag"]] = True
            reward = stage.get("reward")
            if reward:
                inv = state["character"]["inventory"]
                inv[reward] = inv.get(reward, 0) + 1
            updates.append({"quest": qid, "stage": stage.get("id"), "objective": stage.get("objective")})
    return updates
