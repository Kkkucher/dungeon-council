import json

from dc.llm import LLMError
from dc.orchestrator import Orchestrator
from dc.store import Store


class _FakeLLM:
    """Возвращает готовые ответы по очереди (Арбитр → Рассказчик в multi)."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls = 0

    async def chat(self, *args, **kwargs):
        i = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return {"role": "assistant", "content": self.responses[i], "_meta": {"model": "fake"}}


class _FailingLLM:
    async def chat(self, *args, **kwargs):
        raise LLMError("model down")


class _NoopTools:
    def ollama_schema(self, allowed=None):
        return []

    async def call(self, *args, **kwargs):
        return {"ok": False, "message": "noop"}


def _orch(tmp_path, llm):
    store = Store(tmp_path / "t.sqlite3")
    cid = store.create_campaign("t", "bram_fighter.json", "drunken_goose.json")
    return Orchestrator(store, _NoopTools(), llm), store, cid


async def test_turn_rolls_back_state_on_llm_error(tmp_path):
    orch, store, cid = _orch(tmp_path, _FailingLLM())
    before = store.load(cid)
    res = await orch.turn(cid, "пью зелье лечения", "single")
    after = store.load(cid)
    assert res["verdict"] == "error"
    assert after == before


async def test_turn_event_stores_cited_rules(tmp_path):
    verdict = json.dumps({"verdict": "allowed", "rationale": "осмотр — свободное действие",
                          "rule_ids": ["gm.authority"], "facts": []})
    orch, store, cid = _orch(tmp_path, _FakeLLM([verdict, "Ты оглядываешь зал таверны."]))
    res = await orch.turn(cid, "осматриваюсь", "multi")
    assert [r["id"] for r in res["rules"]] == ["gm.authority"]
    events = store.events(cid, kind="turn")
    assert events, "ожидалось событие turn"
    payload = events[-1]["payload"]
    assert "rules" in payload
    assert [r["id"] for r in payload["rules"]] == ["gm.authority"]
