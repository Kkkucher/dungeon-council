import pytest

from dc import engine
from dc.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def campaign_state(store, location="hall"):
    cid = store.create_campaign("t", "bram_fighter.json", "drunken_goose")
    st = store.load(cid)
    if location:
        st["location"] = location
    return st


def test_create_campaign_initializes_quests(store):
    st = campaign_state(store)
    assert st["quests"]["find_sister"]["stage_index"] == 0
    assert st["quests"]["find_sister"]["flags"] == {}


def test_advance_quest_on_has_item(store):
    st = campaign_state(store)
    st["character"]["inventory"]["письмо контрабандистов"] = 1
    updates = engine.advance_quests(st)
    assert len(updates) == 1 and updates[0]["quest"] == "find_sister"
    assert st["quests"]["find_sister"]["stage_index"] == 1
    assert st["quests"]["find_sister"]["flags"]["letter_found"] is True
    assert st["character"]["inventory"]["зелье лечения"] == 3  # 2 стартовых + награда


def test_advance_quest_noop_without_trigger(store):
    st = campaign_state(store)
    assert engine.advance_quests(st) == []
    assert st["quests"]["find_sister"]["stage_index"] == 0


def test_at_location_trigger(store):
    st = campaign_state(store)
    st["module"]["quests"]["find_sister"] = {
        "title": "T", "giver": None,
        "stages": [{"id": "s1", "objective": "дойти до погреба",
                    "trigger": {"type": "at_location", "location": "cellar"}}],
    }
    st["quests"]["find_sister"] = {"stage_index": 0, "flags": {}}
    st["location"] = "cellar"
    updates = engine.advance_quests(st)
    assert len(updates) == 1
    assert st["quests"]["find_sister"]["stage_index"] == 1


def test_has_flag_chained_trigger(store):
    st = campaign_state(store)
    st["module"]["quests"]["find_sister"] = {
        "title": "T", "giver": None,
        "stages": [
            {"id": "s1", "objective": "a", "trigger": {"type": "has_item", "item": "ключ"},
             "set_flag": "opened"},
            {"id": "s2", "objective": "b", "trigger": {"type": "has_flag", "flag": "opened"}},
        ],
    }
    st["quests"]["find_sister"] = {"stage_index": 0, "flags": {}}
    st["character"]["inventory"]["ключ"] = 1
    updates = engine.advance_quests(st)
    assert [u["stage"] for u in updates] == ["s1", "s2"]
    assert st["quests"]["find_sister"]["stage_index"] == 2


def test_active_objectives(store):
    st = campaign_state(store)
    assert engine.active_objectives(st) == ["Найти письмо контрабандистов в тайнике"]
    st["quests"]["find_sister"]["stage_index"] = 1
    assert engine.active_objectives(st) == []


def test_public_state_includes_npcs_and_quests(store):
    st = campaign_state(store)
    ps = engine.public_state(st)
    assert ps["location"]["npcs"][0]["id"] == "innkeeper"
    assert ps["quests"][0]["id"] == "find_sister"
    assert ps["quests"][0]["objective"] == "Найти письмо контрабандистов в тайнике"


def test_mutate_advances_quest(tmp_path):
    from dc import mcp_server

    store = Store(tmp_path / "m.sqlite3")
    mcp_server._store = store
    cid = store.create_campaign("t", "bram_fighter.json", "drunken_goose")
    st = store.load(cid)
    st["location"] = "stash"  # сразу в тайник (без проверки замка) — для чистого теста лута
    store.save(cid, st)

    res = mcp_server._mutate(cid, engine.loot, "loot", item="письмо контрабандистов", qty=1)
    assert res["ok"]
    assert res.get("quest_updates") and res["quest_updates"][0]["quest"] == "find_sister"

    after = store.load(cid)
    assert after["quests"]["find_sister"]["stage_index"] == 1
    assert after["character"]["inventory"]["зелье лечения"] == 3
