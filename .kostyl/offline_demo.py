"""Офлайн-демо-мастер без LLM: правила, кости и проза по шаблонам.

Нужен, чтобы проверить весь флоу (UI, SSE, движок, MCP) без Ollama и без ключей облака.
Подключение: DC_GM_IMPL=.kostyl/offline_demo.py:DemoGameMaster
Это не замена агенту Егора и не участвует в eval.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from dc.store import Store
from dc.tools_client import EngineTools


def _lower(s: str) -> str:
    return (s or "").lower().replace("ё", "е")


class DemoGameMaster:
    def __init__(self, store: Store, tools: EngineTools):
        self.store, self.tools = store, tools

    def describe(self) -> dict[str, Any]:
        return {"kind": "demo", "agent": "offline-demo", "chat": {"kind": "none", "model": "rules",
                                                                  "configured": True}}

    async def health(self) -> dict[str, Any]:
        return {"ok": True, "provider": "demo", "model": "rules",
                "detail": "офлайн-демо: LLM не используется", "agent": "offline-demo"}

    # ---------- разбор заявки ----------
    @staticmethod
    def _target(action: str, state: dict) -> str:
        for e in state["location"]["enemies"]:
            if e["hp"] <= 0:
                continue
            name = _lower(e["name"])
            words = [w for w in name.split() if len(w) > 3]
            if _lower(e["id"]) in action or name in action or any(w in action for w in words):
                return e["id"]
        for e in state["location"]["enemies"]:
            if e["hp"] > 0:
                return e["id"]
        return ""

    async def turn(self, cid: str, action: str, mode: str = "multi", on_event=None,
                   confirm: bool = True) -> dict[str, Any]:
        t0 = time.perf_counter()
        trace_id = uuid.uuid4().hex[:10]
        emit = (lambda **ev: on_event(ev)) if on_event else (lambda **ev: None)
        emit(type="stage", stage="rules", status="run", label="Сверяю правила")
        state = await self.tools.call(cid, "get_state", {})
        emit(type="stage", stage="rules", status="done", detail=["gm.authority", "combat.turn"])
        emit(type="stage", stage="arbiter", status="run", label="Демо-мастер разбирает заявку")
        a = _lower(action)
        c = state["character"]
        results: list[dict[str, Any]] = []
        calls: list[dict[str, Any]] = []

        async def do(name: str, args: dict[str, Any]) -> None:
            res = await self.tools.call(cid, name, args)
            results.append(res)
            calls.append({"tool": name, "args": args, "result": res})
            emit(type="tool", name=name, args=args, ok=bool(res.get("ok")),
                 message=res.get("message"), rule_ids=res.get("rule_ids", []), auto=False)

        def has(*words: str) -> bool:
            return any(w in a for w in words)

        # 1) предметы
        if has("зелье", "отвар", "трав"):
            item = "зелье лечения"
            if "больш" in a:
                item = "зелье большего лечения"
            elif "отвар" in a or "трав" in a:
                item = "травяной отвар" if "травяной отвар" in c["inventory"] else "целительные травы"
            await do("use_item", {"item": item})
        # 2) заклинания
        spell_done = False
        for spell in c["spells_known"]:
            if _lower(spell) in a or (spell == "лечение ран" and has("лечу", "исцел", "лечение")):
                await do("cast_spell", {"spell": spell, "target_id": self._target(a, state)})
                spell_done = True
                break
        # 3) умения
        if has("второе дыхание", "перевожу дух"):
            await do("use_feature", {"feature": "second_wind"})
        if has("всплеск"):
            await do("use_feature", {"feature": "action_surge"})
        if has("скрываюсь", "прячусь", "в тень"):
            await do("use_feature", {"feature": "cunning_action"})
        if has("изгон", "обращаю нежить", "священный символ"):
            await do("use_feature", {"feature": "channel_divinity"})
        # 4) атака
        if not spell_done and has("атак", "бью", "удар", "руб", "стрел", "напада", "копь"):
            weapon = next((w for w in c["weapons"] if _lower(w) in a), None)
            if weapon is None and has("стрел"):
                weapon = next((w for w in c["weapons"] if "лук" in _lower(w) or "арбалет" in _lower(w)), None)
            weapon = weapon or next(iter(c["weapons"]))
            await do("attack", {"weapon": weapon, "target_id": self._target(a, state)})
        # 5) перемещение: ищем название локации в тексте заявки
        if has("иду", "перехожу", "спускаюсь", "поднимаюсь", "выхожу", "бегу", "направляюсь"):
            names = {
                "погреб": "cellar", "кухн": "kitchen", "зал": "hall", "тайник": "stash", "двор": "yard",
                "причал": "docks", "склад": "warehouse", "коллектор": "sewer", "библиотек": "library",
                "комнат": "dorm", "переул": "alley", "черн": "backdoor", "крипт": "crypt",
                "ритуал": "ritual",
            }
            dest = next((lid for word, lid in names.items() if word in a), None)
            if dest:
                await do("move", {"location_id": dest})
        # 6) добыча
        if has("обыск", "забира", "беру", "подбир", "хвата", "снимаю"):
            loot = state["location"]["loot"]
            if loot:
                await do("loot", {"item": next(iter(loot)), "qty": 1})
        # 7) отдых
        if has("отдых", "передохн", "привал", "сплю"):
            await do("rest", {"kind": "long" if "долг" in a or "сплю" in a else "short"})
        # 8) проверка
        if has("осматр", "осмотр", "ищу", "провер", "слушаю", "нюхаю", "вспоминаю", "убежда", "торг"):
            skill = "persuasion" if has("убежда", "торг") else "perception"
            await do("ability_check", {"skill": skill, "dc": 12})
        # 9) конец хода
        if has("завершаю ход", "конец хода", "пропускаю ход"):
            await do("end_turn", {})

        after = await self.tools.call(cid, "get_state", {})
        if after["location"]["enemies"]:
            awake = [e for e in after["location"]["enemies"] if e["hp"] > 0 and "asleep" not in e["conditions"]]
            if awake and after["turn"]["actions"] <= 0 and after["turn"]["attacks_left"] <= 0:
                emit(type="stage", stage="enemies", status="run")
                res = await self.tools.call(cid, "end_turn", {})
                calls.append({"tool": "end_turn", "args": {}, "result": res, "auto": True})
                results.append(res)
                emit(type="tool", name="end_turn", args={}, ok=True, message=res.get("message"),
                     rule_ids=res.get("rule_ids", []), auto=True)
                emit(type="stage", stage="enemies", status="done")

        final_state = await self.tools.call(cid, "get_state", {})
        ok = [r for r in results if r.get("ok")]
        bad = [r for r in results if not r.get("ok")]
        if not results:
            verdict, rationale = "allowed", "Заявка не требует проверки механики: это свободное действие."
        elif ok and bad:
            verdict, rationale = "partial", "Часть заявки проведена через движок, часть отклонена правилами."
        elif ok:
            verdict, rationale = "allowed", "Заявка проведена через движок по правилам."
        else:
            verdict, rationale = "denied", "Движок отклонил заявку: так нельзя по правилам."
        facts = [r.get("message", "") for r in results]
        rule_ids = sorted({rid for r in results for rid in r.get("rule_ids", [])})
        emit(type="stage", stage="arbiter", status="done")
        emit(type="verdict", verdict=verdict, rationale=rationale, facts=facts)
        emit(type="stage", stage="narrator", status="run", label="Демо-рассказчик")
        narration = self._narrate(action, final_state, facts, verdict)
        emit(type="narration", text=narration)
        emit(type="stage", stage="narrator", status="done")
        from dc import rules

        result = {
            "trace_id": trace_id, "mode": mode, "action": action, "narration": narration,
            "verdict": verdict, "rationale": rationale, "facts": facts,
            "rules": [{"id": r.id, "title": r.title, "text": r.text} for rid in rule_ids
                      if (r := rules.get(rid))],
            "tool_calls": calls, "llm_calls": [], "state": final_state,
            "latency_s": round(time.perf_counter() - t0, 2), "error": None, "partial": False,
        }
        self.store.add_event(cid, "turn", {k: result[k] for k in (
            "trace_id", "mode", "action", "narration", "verdict", "rationale", "facts", "rules", "tool_calls",
            "llm_calls", "latency_s")})
        emit(type="state", state=final_state)
        emit(type="done", turn=result)
        return result

    @staticmethod
    def _narrate(action: str, state: dict, facts: list[str], verdict: str) -> str:
        loc = state["location"]
        intro = loc["description"].split(".")[0].strip()
        body = " ".join(facts) if facts else "Ты делаешь то, что задумал, и мир отвечает тишиной."
        if verdict == "denied":
            return f"{intro}. {body} Так не выйдет — здесь решают правила и кости, а не слова. Что делаешь?"
        if verdict == "partial":
            return f"{intro}. {body} Часть замысла сработала, часть — нет. Что дальше?"
        return f"{intro}. {body} Что делаешь?"