import asyncio
import dataclasses

from dc import mcp_server, tools_client
from dc.store import Store
from dc.tools_client import EngineTools


async def test_fault_injection_and_timeout_return_refusal(tmp_path, monkeypatch):
    mcp_server._store = Store(tmp_path / "f.sqlite3")
    cid = mcp_server._store.create_campaign("t", "bram_fighter.json", "drunken_goose.json")
    async with EngineTools(in_memory=True) as tools:
        monkeypatch.setattr(tools_client, "FAULTS", {"roll_dice"})
        res = await tools.call(cid, "roll_dice", {"expr": "1d20"})
        assert res["ok"] is False and res["error"] == "fault_injected"
        assert (await tools.call(cid, "get_state", {}))["location"]["id"] == "hall"  # остальные работают

        monkeypatch.setattr(tools_client, "FAULTS", set())

        async def hang(*a, **kw):
            await asyncio.sleep(5)

        monkeypatch.setattr(tools.session, "call_tool", hang)
        monkeypatch.setattr(tools_client, "settings", dataclasses.replace(tools_client.settings, tool_timeout=0.05))
        res = await tools.call(cid, "get_state", {})
        assert res["ok"] is False and res["error"] == "timeout"

        async def boom(*a, **kw):
            raise ConnectionError("mcp down")

        monkeypatch.setattr(tools.session, "call_tool", boom)
        res = await tools.call(cid, "get_state", {})
        assert res["ok"] is False and res["error"] == "ConnectionError"
