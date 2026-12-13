"""Граф хода. Два режима:

multi  : retrieve rules → Арбитр (tool loop через MCP) → [auto end_turn] → Рассказчик → память
single : retrieve rules → один Мастер (tool loop + проза) → [auto end_turn] → память   (бейзлайн для сравнения)
"""

from __future__ import annotations

import copy
import json
import logging
import time
import uuid
from typing import Any

from . import agents, engine, rules
from .config import settings
from .llm import LLMError, OllamaChat, extract_json
from .store import Store
from .tools_client import EngineTools

log = logging.getLogger("dc.turn")


class Orchestrator:
    def __init__(self, store: Store, tools: EngineTools, llm: OllamaChat):
        self.store, self.tools, self.llm = store, tools, llm

    # ---------- общие шаги ----------
    def _memory(self, cid: str, n: int = 6) -> list[str]:
        out = []
        for ev in self.store.events(cid, limit=n, kind="turn"):
            p = ev["payload"]
            out.append(f"Игрок: {p['action'][:160]} → {p['narration'][:240]}")
        return out

    def _retrieve(self, action: str, state: dict) -> list[dict]:
        q = action + " " + " ".join(state["character"]["weapons"]) + " " + state["character"]["class"]
        found = rules.index().search(q, k=4)
        base = [rules.get("gm.authority"), rules.get("combat.turn")]
        seen, out = set(), []
        for r in [*found, *base]:
            if r and r.id not in seen:
                seen.add(r.id)
                out.append({"id": r.id, "title": r.title, "text": r.text})
        return out

    async def _tool_loop(self, cid: str, model: str, messages: list[dict], allowed: set[str],
                         trace: list[dict]) -> dict:
        schema = self.tools.ollama_schema(allowed)
        msg: dict[str, Any] = {}
        for _ in range(settings.max_tool_rounds):
            msg = await self.llm.chat(model, messages, tools=schema)
            trace.append({"llm": msg.pop("_meta", {})})
            calls = msg.get("tool_calls") or []
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if not calls:
                return msg
            for call in calls:
                fn = call.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                result = await self.tools.call(cid, name, args, allowed)
                trace.append({"tool": name, "args": args, "result": result})
                messages.append({"role": "tool", "tool_name": name,
                                 "content": json.dumps(result, ensure_ascii=False)[:4000]})
        messages.append({"role": "user", "content": "Лимит вызовов инструментов исчерпан. Дай финальный ответ."})
        msg = await self.llm.chat(model, messages)
        trace.append({"llm": msg.pop("_meta", {})})
        return msg

    async def _auto_end_turn(self, cid: str, trace: list[dict]) -> dict | None:
        state = self.store.load(cid)
        t = state["turn"]
        awake = [e for e in engine.alive_enemies(state) if "asleep" not in e["conditions"]]
        if awake and t["actions"] <= 0 and t["attacks_left"] <= 0:
            res = await self.tools.call(cid, "end_turn", {})
            trace.append({"tool": "end_turn", "args": {}, "result": res, "auto": True})
            return res
        return None

    # ---------- ход ----------
    async def turn(self, cid: str, action: str, mode: str = "multi") -> dict[str, Any]:
        trace_id = uuid.uuid4().hex[:10]
        t0 = time.perf_counter()
        snapshot = self.store.load(cid)  # снимок до хода: откат, если ход не применится
        cur = copy.deepcopy(snapshot)
        if engine.begin_turn(cur):  # вне боя экономия действий сбрасывается в начале каждого хода
            self.store.save(cid, cur)
        state = engine.public_state(cur)
        rules_ctx = self._retrieve(action, state)
        memory = self._memory(cid)
        ctx = agents.context_block(state, rules_ctx, memory)
        trace: list[dict] = []
        verdict: dict[str, Any] = {}
        try:
            if mode == "single":
                msgs = [{"role": "system", "content": agents.SINGLE_AGENT_SYSTEM},
                        {"role": "user", "content": f"{ctx}\n\n{agents.player_block(action)}"}]
                final = await self._tool_loop(cid, settings.narrator_model, msgs, agents.SINGLE_AGENT_TOOLS, trace)
                narration = (final.get("content") or "").strip()
                enemy = await self._auto_end_turn(cid, trace)
                if enemy:
                    narration += f"\n\n{enemy['message']}"
            else:
                msgs = [{"role": "system", "content": agents.ARBITER_SYSTEM},
                        {"role": "user", "content": f"{ctx}\n\n{agents.player_block(action)}"}]
                final = await self._tool_loop(cid, settings.arbiter_model, msgs, agents.ARBITER_TOOLS, trace)
                verdict = extract_json(final.get("content", "")) or {}
                if not verdict:
                    msgs.append({"role": "user", "content": "Ответь только JSON-объектом вердикта."})
                    retry = await self.llm.chat(settings.arbiter_model, msgs, fmt="json")
                    trace.append({"llm": retry.pop("_meta", {})})
                    verdict = extract_json(retry.get("content", "")) or {
                        "verdict": "denied", "rationale": "Арбитр не смог вынести решение.", "rule_ids": [],
                        "facts": []}
                enemy = await self._auto_end_turn(cid, trace)
                if enemy:
                    verdict.setdefault("facts", []).append(f"Ход врагов: {enemy['message']}")
                new_state = engine.public_state(self.store.load(cid))
                objectives = [q["objective"] for q in new_state.get("quests", []) if q.get("objective")]
                objectives_txt = "\n".join(f"- {o}" for o in objectives) or "— (явных целей нет)"
                nmsgs = [{"role": "system", "content": agents.NARRATOR_SYSTEM},
                         {"role": "user", "content": (
                             f"<state>\n{json.dumps(new_state, ensure_ascii=False)}\n</state>\n\n"
                             f"<memory>\n" + "\n".join(memory) + "\n</memory>\n\n"
                             f"<verdict>\n{json.dumps(verdict, ensure_ascii=False)}\n</verdict>\n\n"
                             f"<objectives>\n{objectives_txt}\n</objectives>\n\n"
                             f"{agents.player_block(action)}")}]
                nmsg = await self.llm.chat(settings.narrator_model, nmsgs, temperature=0.8)
                trace.append({"llm": nmsg.pop("_meta", {}), "agent": "narrator"})
                narration = (nmsg.get("content") or "").strip()
        except LLMError as e:
            self.store.save(cid, snapshot)  # атомарность: ход не применился — состояние как до хода
            log.error("turn_failed trace=%s err=%s", trace_id, e)
            narration = "⚠ Мастер задумался: локальная модель недоступна. Действие не применено, попробуй ещё раз."
            verdict = {"verdict": "error", "rationale": str(e), "rule_ids": [], "facts": []}
        except Exception:
            self.store.save(cid, snapshot)  # неожиданная ошибка тоже не должна портить состояние
            raise

        cited = [rules.get(i) for i in verdict.get("rule_ids", [])]
        tool_rules = {i for step in trace if "tool" in step and isinstance(step["result"], dict)
                      for i in step["result"].get("rule_ids", [])}
        for i in tool_rules:
            if i not in verdict.get("rule_ids", []):
                cited.append(rules.get(i))
        final_state = engine.public_state(self.store.load(cid))
        objectives = [q["objective"] for q in final_state.get("quests", []) if q.get("objective")]
        result = {
            "trace_id": trace_id, "mode": mode, "action": action, "narration": narration,
            "verdict": verdict.get("verdict"), "rationale": verdict.get("rationale"), "facts": verdict.get("facts"),
            "rules": [{"id": r.id, "title": r.title, "text": r.text} for r in cited if r],
            "tool_calls": [s for s in trace if "tool" in s],
            "llm_calls": [s["llm"] for s in trace if "llm" in s],
            "state": final_state,
            "objectives": objectives,
            "latency_s": round(time.perf_counter() - t0, 2),
        }
        self.store.add_event(cid, "turn", {k: result[k] for k in (
            "trace_id", "mode", "action", "narration", "verdict", "rationale", "facts", "rules", "tool_calls",
            "llm_calls", "objectives", "latency_s")})
        log.info("turn %s", json.dumps({"trace_id": trace_id, "cid": cid, "mode": mode,
                                         "verdict": result["verdict"], "tools": [s["tool"] for s in
                                                                                 result["tool_calls"]],
                                         "latency_s": result["latency_s"]}, ensure_ascii=False))
        return result
