import json

from dc import agents
from dc.orchestrator import Orchestrator
from dc.store import Store


class _NoopTools:
    def ollama_schema(self, allowed=None):
        return []

    async def call(self, *args, **kwargs):
        return {"ok": False, "message": "noop"}


class _ChronicleLLM:
    """Арбитр → вердикт JSON; Рассказчик → проза; летописец (fmt=json) → факты."""

    def __init__(self, facts: list[str] | None = None):
        self.facts = facts or ["факт 1", "факт 2"]

    async def chat(self, model, messages, tools=None, fmt=None, temperature=0.3, retries=2):
        if fmt == "json":
            return {"role": "assistant", "content": json.dumps({"facts": self.facts}), "_meta": {}}
        if temperature == 0.8:
            return {"role": "assistant", "content": "наррация", "_meta": {}}
        return {"role": "assistant",
                "content": json.dumps({"verdict": "allowed", "rationale": "ок",
                                       "rule_ids": ["gm.authority"], "facts": []}), "_meta": {}}


def _orch(tmp_path, llm):
    store = Store(tmp_path / "t.sqlite3")
    cid = store.create_campaign("t", "bram_fighter.json", "drunken_goose")
    return Orchestrator(store, _NoopTools(), llm), store, cid


def test_chronicle_block():
    assert "летопись ещё не начата" in agents.chronicle_block([])
    assert "- факт" in agents.chronicle_block(["факт"])


def test_count_events(tmp_path):
    store = Store(tmp_path / "t.sqlite3")
    cid = store.create_campaign("t", "bram_fighter.json", "drunken_goose")
    store.add_event(cid, "turn", {"a": 1})
    store.add_event(cid, "turn", {"a": 2})
    store.add_event(cid, "tool", {"a": 3})
    assert store.count_events(cid) == 3
    assert store.count_events(cid, "turn") == 2
    assert store.count_events(cid, "chronicle") == 0


async def test_make_chronicle_stores_and_reads(tmp_path):
    orch, store, cid = _orch(tmp_path, _ChronicleLLM(["a", "b"]))
    await orch._make_chronicle(cid, 10)
    assert store.count_events(cid, "chronicle") == 1
    assert orch._chronicle(cid) == ["a", "b"]


async def test_chronicle_generated_every_10_turns(tmp_path):
    orch, store, cid = _orch(tmp_path, _ChronicleLLM(["ф1", "ф2"]))
    for _ in range(9):
        await orch.turn(cid, "осматриваюсь", "multi")
    assert store.count_events(cid, "chronicle") == 0

    await orch.turn(cid, "осматриваюсь", "multi")
    assert store.count_events(cid, "turn") == 10
    assert store.count_events(cid, "chronicle") == 1
    assert orch._chronicle(cid) == ["ф1", "ф2"]
