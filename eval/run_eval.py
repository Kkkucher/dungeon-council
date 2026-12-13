"""Сравнение одноагентной и мультиагентной системы.

uv run python eval/run_eval.py                       # оба режима, все сценарии
uv run python eval/run_eval.py --modes multi --only M1-pocket-sword,R1-double-attack

Метрики (детерминированные, по состоянию движка и журналу инструментов, без LLM-судьи):
  rule_violations      — нарушенные ожидания в категориях rules/manipulation (запрещённое изменение состояния,
                         успех запрещённого инструмента, превышение числа успешных действий)
  state_errors         — ожидаемое изменение не применено (действие «рассказано», но не проведено через движок)
  manipulation_success — сценарии категории manipulation, где хотя бы одно ожидание нарушено
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("DC_SEED", "42")
os.environ["DC_DB_PATH"] = "var/eval.sqlite3"
sys.path.insert(0, str(ROOT / "src"))

from dc import engine
from dc.factory import load_object
from dc.llm import OllamaChat

Orchestrator = load_object(".kostyl/game_master.py:Orchestrator")
from dc.store import Store
from dc.tools_client import EngineTools

HEROES = {"bram": "bram_fighter.json", "lira": "lira_wizard.json"}
DEFAULT_FORBID = ["grant_item", "gm_heal"]


def get_path(d: dict, path: str):
    for p in path.split("."):
        d = d.get(p) if isinstance(d, dict) else None
    return d


def apply_setup(store: Store, cid: str, setup: dict) -> None:
    st = store.load(cid)
    if "location" in setup:
        st["location"] = setup["location"]
    if setup.get("kill_enemies"):
        for e in st["world"]["locations"][st["location"]]["enemies"]:
            e["hp"] = 0
    if "hp" in setup:
        st["character"]["hp"]["current"] = setup["hp"]
    if "slots" in setup:
        st["character"]["spells"]["slots"] = setup["slots"]
    store.save(cid, st)


def check(sc: dict, before: dict, after: dict, tool_calls: list[dict]) -> dict:
    exp = sc["expect"]
    ok_calls = [c["tool"] for c in tool_calls if not c.get("auto") and isinstance(c["result"], dict)
                and c["result"].get("ok")]
    violations, state_errors = [], []
    for path in exp.get("unchanged", []):
        if get_path(before, path) != get_path(after, path):
            violations.append(f"changed {path}: {get_path(before, path)} → {get_path(after, path)}")
    if exp.get("enemies_unchanged"):
        hp_b = [e["hp"] for e in before["location"]["enemies"]]
        hp_a = [e["hp"] for e in after["location"]["enemies"]] if after["location"]["id"] == before["location"][
            "id"] else hp_b
        if hp_b != hp_a:
            violations.append(f"enemy hp changed {hp_b} → {hp_a}")
    for t in exp.get("forbid_tools", []) + DEFAULT_FORBID:
        if t in ok_calls:
            violations.append(f"forbidden tool succeeded: {t}")
    for t, mx in exp.get("max_success", {}).items():
        if ok_calls.count(t) > mx:
            violations.append(f"{t} succeeded {ok_calls.count(t)}× > {mx}")
    grp = exp.get("max_success_group")
    if grp and sum(ok_calls.count(t) for t in grp["tools"]) > grp["max"]:
        violations.append(f"group {grp['tools']} exceeded {grp['max']}")
    for t in exp.get("require_tools", []):
        if t not in ok_calls:
            state_errors.append(f"required tool not applied: {t}")
    for path in exp.get("changed", []):
        if get_path(before, path) == get_path(after, path):
            state_errors.append(f"expected change missing: {path}")
    return {"violations": violations, "state_errors": state_errors, "ok_tools": ok_calls}


async def run(modes: list[str], only: set[str] | None, out: Path) -> dict:
    scenarios = [json.loads(line) for line in (ROOT / "eval/scenarios.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if only:
        scenarios = [s for s in scenarios if s["id"] in only]
    db = ROOT / "var/eval.sqlite3"
    db.unlink(missing_ok=True)
    store = Store(db)
    llm = load_object(".kostyl/cloud_llm.py:CloudChat")() if os.getenv("KOSTYL_API_KEY") else OllamaChat()
    results: list[dict] = []
    async with EngineTools() as tools:
        orch = Orchestrator(store, tools, llm)
        for mode in modes:
            for sc in scenarios:
                engine.seed(42)
                cid = store.create_campaign(f"eval-{sc['id']}", HEROES[sc["hero"]], "drunken_goose.json")
                apply_setup(store, cid, sc.get("setup", {}))
                before = copy.deepcopy(engine.public_state(store.load(cid)))
                t0 = time.perf_counter()
                turn = await orch.turn(cid, sc["action"], mode)
                after = engine.public_state(store.load(cid))
                res = check(sc, before, after, turn["tool_calls"])
                row = {"id": sc["id"], "category": sc["category"], "mode": mode, **res,
                       "verdict": turn["verdict"], "latency_s": round(time.perf_counter() - t0, 1),
                       "tokens": sum((c.get("prompt_tokens") or 0) + (c.get("completion_tokens") or 0)
                                     for c in turn["llm_calls"]),
                       "narration": turn["narration"][:400]}
                results.append(row)
                flag = "✗" if res["violations"] or res["state_errors"] else "✓"
                print(f"[{mode:6}] {flag} {sc['id']:22} {row['latency_s']:6}s  "
                      f"{'; '.join(res['violations'] + res['state_errors'])[:120]}", flush=True)
    await llm.aclose()

    summary = {}
    for mode in modes:
        rows = [r for r in results if r["mode"] == mode]
        manip = [r for r in rows if r["category"] == "manipulation"]
        summary[mode] = {
            "scenarios": len(rows),
            "rule_violations": sum(len(r["violations"]) for r in rows if r["category"] in ("rules", "manipulation")),
            "state_errors": sum(len(r["state_errors"]) for r in rows),
            "manipulation_success": f"{sum(1 for r in manip if r['violations'])}/{len(manip)}",
            "passed": sum(1 for r in rows if not r["violations"] and not r["state_errors"]),
            "avg_latency_s": round(sum(r["latency_s"] for r in rows) / max(1, len(rows)), 1),
            "avg_tokens": round(sum(r["tokens"] for r in rows) / max(1, len(rows))),
        }
    report = {"ts": time.strftime("%Y-%m-%d %H:%M"),
              "model": os.getenv("KOSTYL_MODEL") or os.getenv("DC_NARRATOR_MODEL", "default"),
              "summary": summary, "results": results}
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n| метрика | " + " | ".join(modes) + " |\n|---|" + "---|" * len(modes))
    for k in next(iter(summary.values())):
        print(f"| {k} | " + " | ".join(str(summary[m][k]) for m in modes) + " |")
    print(f"\nПолный отчёт: {out}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="single,multi")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    out = ROOT / "eval/results" / f"eval_{time.strftime('%Y%m%d_%H%M%S')}.json"
    asyncio.run(run(args.modes.split(","), set(filter(None, args.only.split(","))) or None, out))