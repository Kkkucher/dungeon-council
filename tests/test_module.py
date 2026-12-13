import json

import pytest

from dc import module as module_mod
from dc.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def minimal_module() -> dict:
    return {
        "id": "m",
        "title": "М",
        "campaign": {"start_location": "a"},
        "locations": {
            "a": {"title": "A", "description": "d", "exits": ["b"], "enemies": [], "loot": {}},
            "b": {"title": "B", "description": "d", "exits": ["a"], "enemies": [], "loot": {}},
        },
    }


def test_real_module_is_valid():
    assert module_mod.validate_module(module_mod.load_module("drunken_goose")) == []


def test_minimal_module_is_valid():
    assert module_mod.validate_module(minimal_module()) == []


def test_unreachable_location_flagged():
    m = minimal_module()
    m["locations"]["isolated"] = {"title": "I", "description": "d", "exits": [], "enemies": [], "loot": {}}
    errors = module_mod.validate_module(m)
    assert any("недостижима" in e for e in errors)


def test_bad_exit_flagged():
    m = minimal_module()
    m["locations"]["a"]["exits"] = ["b", "ghost"]
    errors = module_mod.validate_module(m)
    assert any("несуществующую" in e for e in errors)


def test_missing_start_flagged():
    m = minimal_module()
    del m["campaign"]["start_location"]
    errors = module_mod.validate_module(m)
    assert any("start_location" in e for e in errors)


def test_npc_quest_scene_refs_flagged():
    m = minimal_module()
    m["npcs"] = {"npc1": {"name": "N", "location": "ghost"}}
    m["quests"] = {"q1": {"title": "Q", "giver": "ghost", "stages": [{"id": "s", "objective": ""}]}}
    m["scenes"] = {"s1": {"location": "ghost", "npc_ids": ["ghost"]}}
    errors = module_mod.validate_module(m)
    assert any("npc 'npc1'" in e for e in errors)
    assert any("квест 'q1'" in e for e in errors)
    assert any("сцена 's1'" in e for e in errors)


def test_quest_trigger_missing_item_flagged():
    m = minimal_module()
    m["quests"] = {"q1": {"title": "Q", "stages": [
        {"id": "s", "objective": "x", "trigger": {"type": "has_item"}}]}}
    errors = module_mod.validate_module(m)
    assert any("has_item без item" in e for e in errors)


def test_quest_unknown_trigger_flagged():
    m = minimal_module()
    m["quests"] = {"q1": {"title": "Q", "stages": [
        {"id": "s", "objective": "x", "trigger": {"type": "bogus"}}]}}
    errors = module_mod.validate_module(m)
    assert any("неизвестный тип триггера" in e for e in errors)


def test_quest_at_location_bad_ref_flagged():
    m = minimal_module()
    m["quests"] = {"q1": {"title": "Q", "stages": [
        {"id": "s", "objective": "x", "trigger": {"type": "at_location", "location": "ghost"}}]}}
    errors = module_mod.validate_module(m)
    assert any("at_location" in e for e in errors)


def test_list_modules_includes_drunken_goose():
    ids = [m["id"] for m in module_mod.list_modules()]
    assert "drunken_goose" in ids


def test_create_campaign_rejects_unreachable_module(store, tmp_path, monkeypatch):
    monkeypatch.setattr(module_mod, "MODULES_DIR", tmp_path)
    bad = minimal_module()
    bad["locations"]["isolated"] = {"title": "I", "description": "d", "exits": [], "enemies": [], "loot": {}}
    (tmp_path / "bad.json").write_text(json.dumps(bad, ensure_ascii=False))
    with pytest.raises(ValueError, match="недостижима"):
        store.create_campaign("t", "bram_fighter.json", "bad")


def test_create_campaign_missing_module(store):
    with pytest.raises(FileNotFoundError):
        store.create_campaign("t", "bram_fighter.json", "нет_такого_модуля")
