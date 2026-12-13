import pytest

from dc import engine
from dc.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def new_state(store, hero="bram_fighter.json", location=None, scenario="drunken_goose.json"):
    cid = store.create_campaign("t", hero, scenario)
    st = store.load(cid)
    if location:
        st["location"] = location
    return st


def fixed_d20(value=10):
    return lambda advantage="none": {"rolls": [value], "used": value, "mode": advantage}


def test_rogue_cunning_action_gives_sneak_attack(store, monkeypatch):
    st = new_state(store, "ten_rogue.json", "cellar")
    monkeypatch.setattr(engine, "d20", fixed_d20(10))
    res = engine.use_feature(st, "cunning_action")
    assert res["ok"] and "hidden" in st["character"]["conditions"]
    hit = engine.attack(st, "рапира", "goblin")
    assert hit["ok"] and hit["hit"]
    assert "features.sneak-attack" in hit["rule_ids"]
    assert "скрытая атака" in hit["message"]
    assert "hidden" not in st["character"]["conditions"]


def test_ranged_weapon_cites_ranged_rule(store, monkeypatch):
    st = new_state(store, "ten_rogue.json", "cellar")
    monkeypatch.setattr(engine, "d20", fixed_d20(12))
    res = engine.attack(st, "короткий лук", "goblin")
    assert res["ok"] and "combat.ranged" in res["rule_ids"]


def test_cleric_healing_spends_slot_and_bonus(store):
    st = new_state(store, "agnes_cleric.json", "hall")
    st["character"]["hp"]["current"] = 5
    before = st["character"]["hp"]["current"]
    res = engine.cast_spell(st, "лечение ран")
    assert res["ok"] and st["character"]["hp"]["current"] > before
    assert st["character"]["spells"]["slots"]["1"] == 2
    st["turn"]["actions"], st["turn"]["bonus"] = 1, 1
    res = engine.cast_spell(st, "исцеляющее слово")
    assert res["ok"] and st["turn"]["actions"] == 1 and st["turn"]["bonus"] == 0
    assert "spells.healing-word" in res["rule_ids"]


def test_sacred_flame_save(store, monkeypatch):
    st = new_state(store, "agnes_cleric.json", "cellar")
    monkeypatch.setattr(engine, "d20", fixed_d20(1))
    fail = engine.cast_spell(st, "священное пламя", "goblin")
    assert fail["ok"] and fail["success"] is False and fail["damage"] > 0
    st["turn"]["actions"] = 1
    monkeypatch.setattr(engine, "d20", fixed_d20(20))
    success = engine.cast_spell(st, "священное пламя", "rat1")
    assert success["ok"] and success["success"] is True


def test_skeleton_vulnerable_to_bludgeoning(store, monkeypatch):
    st = new_state(store, "agnes_cleric.json", "crypt", "stolen_grimoire.json")
    monkeypatch.setattr(engine, "d20", fixed_d20(15))
    res = engine.attack(st, "булава", "skeleton1")
    assert res["ok"] and "уязвимость" in res["message"]


def test_channel_divinity_frightens_undead(store):
    st = new_state(store, "agnes_cleric.json", "crypt", "stolen_grimoire.json")
    res = engine.use_feature(st, "channel_divinity")
    assert res["ok"] and "frightened" in st["world"]["locations"]["crypt"]["enemies"][0]["conditions"]
    assert st["character"]["features"]["channel_divinity"] == 0
    turn = engine.end_turn(st)
    assert "в ужасе" in turn["message"]
    assert "frightened" not in st["world"]["locations"]["crypt"]["enemies"][0]["conditions"]


def test_kill_awards_xp_and_loot(store, monkeypatch):
    st = new_state(store, location="cellar")
    rat = st["world"]["locations"]["cellar"]["enemies"][0]
    rat["hp"] = 1
    rat["loot"] = {"золотые монеты": 3}
    before_gold = st["world"]["locations"]["cellar"]["loot"]["золотые монеты"]
    monkeypatch.setattr(engine, "d20", fixed_d20(15))
    assert engine.attack(st, "длинный меч", rat["id"])["ok"]
    assert st["character"]["xp"] == rat["xp"]
    assert st["world"]["locations"]["cellar"]["loot"]["золотые монеты"] == before_gold + 3


def test_multiattack_enemy_attacks_twice(store):
    st = new_state(store, location="sewer")
    st["world"]["locations"]["sewer"]["enemies"] = [{
        "id": "thug1", "name": "громила", "kind": "человек", "ac": 11, "hp": 32, "hp_max": 32,
        "attack_bonus": 4, "damage": "1d6+2", "attacks": 2, "xp": 100, "tags": ["humanoid"],
        "conditions": [], "hostile": True,
    }]
    engine.seed(3)
    res = engine.end_turn(st)
    assert len(res["enemy_log"]) == 2


def test_greater_potion_and_turn_conditions(store):
    st = new_state(store, location="hall")
    st["character"]["inventory"]["зелье большего лечения"] = 1
    st["character"]["hp"]["current"] = 4
    res = engine.use_item(st, "зелье большего лечения")
    assert res["ok"] and st["character"]["hp"]["current"] > 4
    assert "items.greater-healing-potion" in res["rule_ids"]


def test_move_marks_visited(store):
    st = new_state(store, location="hall")
    assert engine.move(st, "cellar")["ok"]
    assert "cellar" in st["visited"]