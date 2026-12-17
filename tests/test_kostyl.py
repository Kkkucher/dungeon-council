import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar

import pytest

from dc import mcp_server
from dc.factory import load_object
from dc.llm import LLMError
from dc.models import Scenario
from dc.store import Store
from dc.tools_client import EngineTools


class CloudAgentHandler(BaseHTTPRequestHandler):
    calls: ClassVar[list] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        CloudAgentHandler.calls.append(body)
        system = ""
        for message in body.get("messages", []):
            if message.get("role") == "system":
                system += message.get("content", "")
        last = body.get("messages", [{}])[-1] if body.get("messages") else {}
        if "Ты — Рассказчик" in system:
            message = {"role": "assistant", "content": "Ты осматриваешься: зал пуст, пахнет элем."}
        elif last.get("role") == "tool":
            message = {"role": "assistant", "content": json.dumps({
                "verdict": "allowed",
                "rationale": "Проверка Внимательности проведена движком.",
                "rule_ids": ["checks.ability"],
                "facts": ["Проверка прошла"],
            }, ensure_ascii=False)}
        else:
            message = {"role": "assistant", "content": "", "reasoning_content": "Нужно проверить Внимательность.",
                       "tool_calls": [{
                           "id": "call_1", "type": "function",
                           "function": {"name": "ability_check", "arguments": '{"skill": "perception", "dc": 5}'},
                       }]}
        payload = {"choices": [{"message": message}],
                   "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class MockHandler(BaseHTTPRequestHandler):
    bodies: ClassVar[list] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        MockHandler.bodies.append(body)
        payload = {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "готово",
                    "tool_calls": [{
                        "id": "call_x",
                        "type": "function",
                        "function": {"name": "attack", "arguments": '{"weapon": "меч"}'},
                    }],
                }
            }],
            "usage": {"prompt_tokens": 11, "completion_tokens": 4},
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def mock_cloud():
    server = HTTPServer(("127.0.0.1", 0), MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    MockHandler.bodies = []
    yield "http://127.0.0.1:" + str(server.server_port) + "/v1"
    server.shutdown()


async def test_cloud_chat_converts_tool_messages(mock_cloud, monkeypatch):
    monkeypatch.setenv("KOSTYL_API_URL", mock_cloud)
    monkeypatch.setenv("KOSTYL_API_KEY", "test-key")
    CloudChat = load_object(".kostyl/cloud_llm.py:CloudChat")
    chat = CloudChat()
    first = await chat.chat("mock", [{"role": "user", "content": "бей"}],
                            tools=[{"type": "function", "function": {"name": "attack", "parameters": {}}}])
    assert first["tool_calls"][0]["function"]["arguments"] == {"weapon": "меч"}
    assert MockHandler.bodies[-1]["tool_choice"] == "auto"

    messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": "",
         "tool_calls": [{"function": {"name": "attack", "arguments": {"weapon": "меч"}}}]},
        {"role": "tool", "tool_name": "attack", "content": '{"ok": true}'},
    ]
    await chat.chat("mock", messages)
    sent = MockHandler.bodies[-1]["messages"]
    assistant = [m for m in sent if m.get("tool_calls")][-1]
    tool_message = [m for m in sent if m.get("role") == "tool"][-1]
    assert tool_message["tool_call_id"] == assistant["tool_calls"][0]["id"]
    await chat.aclose()


async def test_damir_fallback_world_is_valid(monkeypatch):
    monkeypatch.delenv("KOSTYL_API_KEY", raising=False)
    Generator = load_object(".kostyl/damir_world.py:CloudWorldGenerator")
    world = await Generator().generate("Затопленная шахта под портом", hero_level=1)
    scenario = Scenario.model_validate(world)
    assert scenario.id.startswith("gen_")
    assert scenario.start in scenario.locations
    assert len(scenario.locations) >= 5

async def test_egor_facade_selects_demo_without_key(tmp_path, monkeypatch):
    monkeypatch.delenv("KOSTYL_API_KEY", raising=False)
    store = Store(tmp_path / "facade.sqlite3")
    mcp_server._store = store
    GameMaster = load_object(".kostyl/egor_agent.py:GameMaster")
    async with EngineTools(in_memory=True) as tools:
        gm = GameMaster(store, tools)
        health = await gm.health()
    assert health["provider"] == "demo"
    assert gm.describe()["kind"] == "demo"


def test_egor_facade_selects_cloud_with_key(tmp_path, monkeypatch):
    monkeypatch.setenv("KOSTYL_API_KEY", "test-key")
    monkeypatch.setenv("KOSTYL_API_URL", "http://127.0.0.1:9/v1")
    GameMaster = load_object(".kostyl/egor_agent.py:GameMaster")
    store = Store(tmp_path / "facade2.sqlite3")
    gm = GameMaster(store, None)
    assert gm.describe()["agent"] == "kostyl-cloud"

async def test_cloud_facade_runs_full_turn(tmp_path, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), CloudAgentHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    CloudAgentHandler.calls = []
    monkeypatch.setenv("KOSTYL_API_URL", "http://127.0.0.1:" + str(server.server_port) + "/v1")
    monkeypatch.setenv("KOSTYL_API_KEY", "test-key")
    monkeypatch.setenv("KOSTYL_MODEL", "mock-model")
    store = Store(tmp_path / "cloud.sqlite3")
    mcp_server._store = store
    cid = store.create_campaign("cloud", hero_id="bram", scenario_id="missing_sister")
    GameMaster = load_object(".kostyl/egor_agent.py:GameMaster")
    try:
        async with EngineTools(in_memory=True) as tools:
            gm = GameMaster(store, tools)
            events = []
            result = await gm.turn(cid, "Осматриваюсь внимательно", "multi", on_event=events.append)
        assert result["error"] is None, result.get("error")
        assert result["verdict"] == "allowed"
        assert "осматриваешься" in result["narration"]
        assert [call["tool"] for call in result["tool_calls"]] == ["ability_check"]
        assert any(event["type"] == "done" for event in events)
        assert any(event["type"] == "tool" for event in events)
        assert len(CloudAgentHandler.calls) >= 3
        followup = CloudAgentHandler.calls[1]
        assistant_with_tool = next(m for m in followup["messages"] if m.get("tool_calls"))
        assert assistant_with_tool["reasoning_content"] == "Нужно проверить Внимательность."
    finally:
        server.shutdown()

# ---------- этап 0 (перенос из feat/game-master-agent) ----------

def test_arbiter_has_no_gm_mutation_tools():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(".kostyl").resolve()))
    import prompts

    assert not (prompts.ARBITER_TOOLS & prompts.GM_TOOLS)
    assert "roll_dice" in prompts.ARBITER_TOOLS
    assert "attack" in prompts.ARBITER_TOOLS
    assert "grant_item" not in prompts.ARBITER_TOOLS


class _FailingLLM:
    async def chat(self, *args, **kwargs):
        raise LLMError("model down")


class _NoopTools:
    def ollama_schema(self, allowed=None):
        return []

    async def call(self, *args, **kwargs):
        return {"ok": False, "message": "noop"}


async def test_turn_rolls_back_state_on_llm_error(tmp_path):
    Orchestrator = load_object(".kostyl/game_master.py:Orchestrator")
    store = Store(tmp_path / "atomic.sqlite3")
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    orch = Orchestrator(store, _NoopTools(), _FailingLLM())
    before = store.load(cid)
    res = await orch.turn(cid, "осматриваюсь", "multi")
    after = store.load(cid)
    assert res["verdict"] == "error"
    assert after == before


# ---------- подтверждения (значимые действия + память) ----------

class _ScriptedLLM:
    """Арбитр → вызов move, затем вердикт; Рассказчик → проза."""

    def __init__(self):
        self.responses = [
            {"role": "assistant", "content": "",
             "tool_calls": [{"function": {"name": "move", "arguments": {"location_id": "cellar"}}}]},
            {"role": "assistant", "content": json.dumps(
                {"verdict": "allowed", "rationale": "переход", "rule_ids": ["movement.locations"], "facts": []})},
            {"role": "assistant", "content": "Ты спускаешься в погреб."},
        ]
        self.i = 0

    async def chat(self, *args, **kwargs):
        r = self.responses[min(self.i, len(self.responses) - 1)]
        self.i += 1
        return r


def _confirm_orch(store, tools):
    return load_object(".kostyl/game_master.py:Orchestrator")(store, tools, _ScriptedLLM())


async def test_turn_requires_confirmation_then_confirm_commits(tmp_path):
    store = Store(tmp_path / "confirm.sqlite3")
    mcp_server._store = store
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    async with EngineTools(in_memory=True) as tools:
        orch = _confirm_orch(store, tools)
        res = await orch.turn(cid, "иду в погреб", "multi", confirm=False)
        assert res.get("requires_confirm") is True
        assert res.get("pending_id")
        assert store.load(cid)["location"] == "hall"  # состояние откачено, не применено

        out = orch.confirm_turn(res["pending_id"])
        assert out.get("confirmed") is True
        assert store.load(cid)["location"] == "cellar"  # подтверждено и применено


async def test_turn_discard_leaves_state_unchanged(tmp_path):
    store = Store(tmp_path / "discard.sqlite3")
    mcp_server._store = store
    cid = store.create_campaign("c", hero_id="bram", scenario_id="missing_sister")
    async with EngineTools(in_memory=True) as tools:
        orch = _confirm_orch(store, tools)
        res = await orch.turn(cid, "иду в погреб", "multi", confirm=False)
        assert store.load(cid)["location"] == "hall"
        assert orch.discard_turn(res["pending_id"]) is True
        assert store.load(cid)["location"] == "hall"  # отменено, ничего не изменилось
