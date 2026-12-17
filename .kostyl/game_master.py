"""Заглушка Егора: граф хода. Лежит в .kostyl, ядро вызывает только GameMasterAgent.

Два режима:

multi  : retrieve rules → Арбитр (tool loop через MCP) → [auto end_turn] → Рассказчик → память
single : retrieve rules → один Мастер (tool loop + проза) → [auto end_turn] → память   (бейзлайн для сравнения)

`on_event` получает события для SSE: stage/tool/verdict/narration/state/error/done.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any

import prompts as agents

from dc import engine, rules
from dc.config import settings
from dc.contracts import EventSink
from dc.llm import LLMError, OllamaChat, extract_json
from dc.security import sanitize_untrusted
from dc.store import Store
from dc.tools_client import EngineTools

log = logging.getLogger("dc.turn")

CHRONICLE_KEEP_RECENT = 6      # сколько последних ходов остаётся в краткосрочной памяти
CHRONICLE_MAX_FACTS = 16       # предел фактов летописи, чтобы не раздувать контекст

# Инструменты, реально меняющие состояние (значимые действия требуют подтверждения).
MUTATING_TOOLS = {"attack", "cast_spell", "use_item", "use_feature", "loot", "drop_item", "move", "rest",
                  "end_turn", "grant_item", "gm_heal", "gm_damage"}


class Orchestrator:
    def __init__(self, store: Store, tools: EngineTools, llm: OllamaChat):
        self.store, self.tools, self.llm = store, tools, llm
        self._pending: dict[str, dict[str, Any]] = {}  # pending_id -> {cid, state, result}

    # ---------- сервис ----------
    def describe(self) -> dict[str, Any]:
        return {"kind": "multi-agent", "agent": "kostyl-cloud", "chat": self.llm.describe()}

    async def health(self) -> dict[str, Any]:
        h = await self.llm.health()
        return {"ok": h.get("ok", False), "provider": h.get("kind"), "model": h.get("model"),
                "detail": h.get("detail", ""), "agent": "kostyl-cloud"}

    @staticmethod
    def _emit(on_event: EventSink | None, **event: Any) -> None:
        if on_event is None:
            return
        try:
            on_event(event)
        except Exception:  # UI не должен ломать ход
            log.exception("event_sink_failed")

    # ---------- общие шаги ----------
    def _chronicle_update(self, cid: str) -> list[str]:
        """Летопись кампании — долговременная память.

        Ходы старше последних шести сжимаются в устойчивые факты «действие → вердикт» и
        сохраняются в состоянии кампании. Так события не теряются между сессиями и не
        упираются в шестиходовое окно контекста.
        """
        state = self.store.load(cid)
        turns = self.store.events(cid, limit=500, kind="turn")
        if len(turns) <= CHRONICLE_KEEP_RECENT:
            return list(state.get("chronicle", []))
        seen = set(state.get("chronicle_ids", []))
        lines = list(state.get("chronicle", []))
        added = 0
        for ev in turns[:-CHRONICLE_KEEP_RECENT]:
            if ev["id"] in seen:
                continue
            p = ev["payload"]
            verdict = p.get("verdict") or "?"
            rationale = (p.get("rationale") or "").strip()
            line = f"{p.get('action', '')[:120]} → {verdict}"
            if rationale:
                line += f" ({rationale[:160]})"
            lines.append(line)
            seen.add(ev["id"])
            added += 1
        if added:
            state["chronicle"] = lines[-CHRONICLE_MAX_FACTS:]
            state["chronicle_ids"] = sorted(seen)[-CHRONICLE_MAX_FACTS:]
            self.store.save(cid, state)
        return list(state.get("chronicle", []))

    def _memory(self, cid: str, state: dict | None = None, n: int = 6) -> list[str]:
        state = state or self.store.load(cid)
        from dc import profile  # сведения о пользователе переживают чаты и перезапуск

        out = profile.context_lines()
        out += [f"Летопись: {line}" for line in state.get("chronicle", [])]
        for ev in self.store.events(cid, limit=n, kind="turn"):
            p = ev["payload"]
            out.append(f"Игрок: {p['action'][:160]} → {p['narration'][:240]}")
        return out

    def _retrieve(self, action: str, state: dict) -> list[dict]:
        q = action + " " + " ".join(state["character"]["weapons"]) + " " + state["character"]["class"]
        found = rules.doc_index().search(q, k=4)
        base = [rules.get("gm.authority"), rules.get("combat.turn")]
        seen, out = set(), []
        for d in [*found, *base]:
            if not d:
                continue
            if d.id in seen:
                continue
            seen.add(d.id)
            out.append({"source": getattr(d, "source", "rules"), "id": d.id, "title": d.title,
                        "text": sanitize_untrusted(d.text)})
        return out

    async def _tool_loop(self, cid: str, model: str, messages: list[dict], allowed: set[str],
                         trace: list[dict], on_event: EventSink | None = None) -> dict:
        schema = self.tools.ollama_schema(allowed)
        msg: dict[str, Any] = {}
        for round_no in range(settings.max_tool_rounds):
            self._emit(on_event, type="stage", stage="agent", status="run",
                       detail=f"шаг {round_no + 1}")
            msg = await self.llm.chat(model, messages, tools=schema)
            trace.append({"llm": msg.pop("_meta", {})})
            calls = msg.get("tool_calls") or []
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls", "reasoning_content")})
            if not calls:
                self._emit(on_event, type="stage", stage="agent", status="done")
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
                self._emit(on_event, type="tool", name=name, args=args,
                           ok=bool(result.get("ok")) if isinstance(result, dict) else None,
                           message=result.get("message") if isinstance(result, dict) else None,
                           rule_ids=result.get("rule_ids", []) if isinstance(result, dict) else [],
                           auto=False)
                messages.append({"role": "tool", "tool_name": name,
                                 "content": sanitize_untrusted(json.dumps(result, ensure_ascii=False), limit=4000)})
        messages.append({"role": "user", "content": "Лимит вызовов инструментов исчерпан. Дай финальный ответ."})
        msg = await self.llm.chat(model, messages)
        trace.append({"llm": msg.pop("_meta", {})})
        self._emit(on_event, type="stage", stage="agent", status="done", detail="лимит инструментов")
        return msg

    async def _auto_end_turn(self, cid: str, trace: list[dict], on_event: EventSink | None = None) -> dict | None:
        state = self.store.load(cid)
        t = state["turn"]
        awake = [e for e in engine.alive_enemies(state) if "asleep" not in e["conditions"]]
        if awake and t["actions"] <= 0 and t["attacks_left"] <= 0:
            self._emit(on_event, type="stage", stage="enemies", status="run")
            res = await self.tools.call(cid, "end_turn", {})
            trace.append({"tool": "end_turn", "args": {}, "result": res, "auto": True})
            self._emit(on_event, type="tool", name="end_turn", args={}, ok=True,
                       message=res.get("message"), rule_ids=res.get("rule_ids", []), auto=True)
            self._emit(on_event, type="stage", stage="enemies", status="done")
            return res
        return None

    # ---------- ход ----------
    async def turn(self, cid: str, action: str, mode: str = "multi",
                   on_event: EventSink | None = None, confirm: bool = True) -> dict[str, Any]:
        trace_id = uuid.uuid4().hex[:10]
        t0 = time.perf_counter()
        snapshot = self.store.load(cid)  # снимок до хода: откат, если ход не применится
        chronicle = self._chronicle_update(cid)
        if chronicle:
            self._emit(on_event, type="stage", stage="memory", status="done",
                       detail=f"летопись: {len(chronicle)} факт(ов)")
        self._emit(on_event, type="stage", stage="rules", status="run", label="Сверяю правила")
        raw_state = self.store.load(cid)
        if engine.begin_turn(raw_state):  # вне боя экономия действий сбрасывается в начале каждого хода
            self.store.save(cid, raw_state)
        state = engine.public_state(raw_state)
        rules_ctx = self._retrieve(action, state)
        memory = self._memory(cid, raw_state)
        self._emit(on_event, type="stage", stage="rules", status="done",
                   detail=[r["id"] for r in rules_ctx])
        ctx = agents.context_block(state, rules_ctx, memory)
        trace: list[dict] = []
        verdict: dict[str, Any] = {}
        narration = ""
        error: str | None = None
        partial = False
        try:
            if mode == "single":
                self._emit(on_event, type="stage", stage="single", status="run",
                           label="Мастер ведёт сцену")
                msgs = [{"role": "system", "content": agents.SINGLE_AGENT_SYSTEM},
                        {"role": "user", "content": f"{ctx}\n\n{agents.player_block(action)}"}]
                final = await self._tool_loop(cid, settings.narrator_model, msgs, agents.SINGLE_AGENT_TOOLS,
                                              trace, on_event)
                narration = (final.get("content") or "").strip()
                enemy = await self._auto_end_turn(cid, trace, on_event)
                if enemy:
                    narration += f"\n\n{enemy['message']}"
                self._emit(on_event, type="stage", stage="single", status="done")
            else:
                self._emit(on_event, type="stage", stage="arbiter", status="run",
                           label="Арбитр проверяет заявку")
                msgs = [{"role": "system", "content": agents.ARBITER_SYSTEM},
                        {"role": "user", "content": f"{ctx}\n\n{agents.player_block(action)}"}]
                final = await self._tool_loop(cid, settings.arbiter_model, msgs, agents.ARBITER_TOOLS,
                                              trace, on_event)
                verdict = extract_json(final.get("content", "")) or {}
                if not verdict:
                    msgs.append({"role": "user", "content": "Ответь только JSON-объектом вердикта."})
                    retry = await self.llm.chat(settings.arbiter_model, msgs, fmt="json")
                    trace.append({"llm": retry.pop("_meta", {})})
                    verdict = extract_json(retry.get("content", "")) or {
                        "verdict": "denied", "rationale": "Арбитр не смог вынести решение.", "rule_ids": [],
                        "facts": []}
                self._emit(on_event, type="stage", stage="arbiter", status="done")
                self._emit(on_event, type="verdict", verdict=verdict.get("verdict"),
                           rationale=verdict.get("rationale"), facts=verdict.get("facts", []))
                enemy = await self._auto_end_turn(cid, trace, on_event)
                if enemy:
                    verdict.setdefault("facts", []).append(f"Ход врагов: {enemy['message']}")
                new_state = engine.public_state(self.store.load(cid))
                objectives = [q["objective"] for q in new_state.get("quests", []) if q.get("objective")]
                objectives_txt = "\n".join(f"- {o}" for o in objectives) or "— (явных целей нет)"
                self._emit(on_event, type="stage", stage="narrator", status="run",
                           label="Рассказчик пишет сцену")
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
                self._emit(on_event, type="stage", stage="narrator", status="done")
        except LLMError as e:
            self.store.save(cid, snapshot)  # атомарность: ход не применился — состояние как до хода
            error = str(e)
            log.error("turn_failed trace=%s err=%s", trace_id, e)
            narration = ("⚠ Мастер задумался: модель недоступна. Действие не применено, "
                         "состояние не изменилось.")
            verdict = {"verdict": "error", "rationale": error, "rule_ids": [], "facts": []}
            self._emit(on_event, type="error", message=narration, detail=error, partial=False)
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
            "error": error, "partial": partial,
        }
        full_state = self.store.load(cid)  # полное состояние после хода (до отката)
        significant = any(
            s.get("tool") in MUTATING_TOOLS and isinstance(s.get("result"), dict) and s["result"].get("ok")
            for s in result["tool_calls"]
        )
        if narration:
            self._emit(on_event, type="narration", text=narration)
        self._emit(on_event, type="state", state=result["state"])
        if confirm or not significant:
            self._commit(cid, result, on_event)
        else:
            # значимое действие и запись в память — только после согласия пользователя
            self.store.save(cid, snapshot)
            pid = uuid.uuid4().hex[:10]
            self._pending[pid] = {"cid": cid, "state": full_state, "result": result}
            result["pending_id"] = pid
            result["requires_confirm"] = True
            self._emit(on_event, type="done", turn=result, pending_id=pid, requires_confirm=True)
        log.info("turn %s", json.dumps({"trace_id": trace_id, "cid": cid, "mode": mode,
                                         "verdict": result["verdict"], "tools": [s["tool"] for s in
                                                                                 result["tool_calls"]],
                                         "latency_s": result["latency_s"],
                                         "requires_confirm": result.get("requires_confirm", False)},
                                        ensure_ascii=False))
        return result

    def _commit(self, cid: str, result: dict[str, Any], on_event: EventSink | None) -> None:
        self.store.add_event(cid, "turn", {k: result[k] for k in (
            "trace_id", "mode", "action", "narration", "verdict", "rationale", "facts", "rules", "tool_calls",
            "llm_calls", "latency_s")})
        self._emit(on_event, type="done", turn=result)

    def confirm_turn(self, pending_id: str, on_event: EventSink | None = None) -> dict[str, Any]:
        """Подтвердить отложенный ход: состояние и журнал фиксируются, летопись — тоже."""
        p = self._pending.pop(pending_id, None)
        if p is None:
            return {"ok": False, "message": "подтверждение не найдено или уже обработано"}
        cid = p["cid"]
        result = p["result"]
        self.store.save(cid, p["state"])
        self._commit(cid, result, on_event)
        result["confirmed"] = True
        return result

    def discard_turn(self, pending_id: str) -> bool:
        """Отклонить отложенный ход: состояние не менялось, отменяем."""
        return self._pending.pop(pending_id, None) is not None