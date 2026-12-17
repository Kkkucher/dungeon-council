from dc import mcp_server
from dc.store import Store
from dc.tools_client import EngineTools


async def test_mcp_tools_hide_campaign_id_and_mutate_state(tmp_path):
    mcp_server._store = Store(tmp_path / "m.sqlite3")
    cid = mcp_server._store.create_campaign("t", "bram_fighter.json", "drunken_goose.json")
    async with EngineTools(in_memory=True) as tools:
        assert {"attack", "cast_spell", "get_state", "grant_item", "lookup_rules"} <= set(tools.tools)
        for t in tools.ollama_schema():
            assert "campaign_id" not in t["function"]["parameters"].get("properties", {})

        state = await tools.call(cid, "get_state", {})
        assert state["location"]["id"] == "hall"

        # модель пытается подсунуть чужой campaign_id — он отбрасывается
        res = await tools.call(cid, "move", {"location_id": "cellar", "campaign_id": "evil"})
        assert res["ok"]
        assert mcp_server._store.load(cid)["location"] == "cellar"

        rules = await tools.call(cid, "lookup_rules", {"query": "зелье лечения"})
        assert any("healing-potion" in r["id"] or "зелье лечения" in r["title"].lower() for r in rules)

        denied = await tools.call(cid, "grant_item", {"item": "x", "qty": 1, "justification": "y"},
                                  allowed={"attack"})
        assert not denied["ok"]
