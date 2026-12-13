"""Долговременная память: летопись кампании (FR-10)."""

from dc.factory import load_object
from dc.store import Store

Orchestrator = load_object(".kostyl/game_master.py:Orchestrator")


def _add_turn(store: Store, cid: str, i: int) -> None:
    store.add_event(cid, "turn", {
        "action": f"шаг {i}", "narration": f"сцена {i}",
        "verdict": "allowed", "rationale": f"причина {i}",
    })


def test_chronicle_keeps_recent_turns_and_dedupes(tmp_path):
    store = Store(tmp_path / "chronicle.sqlite3")
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    orch = Orchestrator(store, None, None)
    for i in range(10):
        _add_turn(store, cid, i)

    facts = orch._chronicle_update(cid)
    assert len(facts) == 4  # 10 ходов минус 6 в краткосрочной памяти
    assert facts[0].startswith("шаг 0") and "allowed" in facts[0]

    # повторный вызов не дублирует уже сжатые ходы и не трогает свежие
    assert orch._chronicle_update(cid) == facts


def test_chronicle_is_bounded(tmp_path):
    store = Store(tmp_path / "bounded.sqlite3")
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    orch = Orchestrator(store, None, None)
    for i in range(60):
        _add_turn(store, cid, i)

    facts = orch._chronicle_update(cid)
    assert len(facts) <= 16
    assert facts[-1].startswith("шаг 53")  # ходы 54–59 остаются в краткосрочной памяти


def test_memory_includes_chronicle(tmp_path):
    store = Store(tmp_path / "memory.sqlite3")
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    orch = Orchestrator(store, None, None)
    for i in range(8):
        _add_turn(store, cid, i)
    orch._chronicle_update(cid)

    memory = orch._memory(cid, store.load(cid))
    chronicle = [m for m in memory if m.startswith("Летопись:")]
    assert len(chronicle) == 2
    assert "шаг 0" in chronicle[0]
    assert any(m.startswith("Игрок: шаг 7") for m in memory)
