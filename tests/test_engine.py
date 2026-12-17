import pytest

from dc import engine
from dc.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def new_state(store, hero="bram_fighter.json", location=None):
    cid = store.create_campaign("t", hero, "drunken_goose.json")
    st = store.load(cid)
    if location:
        st["location"] = location
    return st


def test_roll_parsing():
    engine.seed(1)
    r = engine.roll("2d6+3")
    assert len(r["rolls"]) == 2 and r["total"] == sum(r["rolls"]) + 3
    with pytest.raises(ValueError):
        engine.roll("1000d7")


def test_level3_fighter_gets_one_attack_per_turn(store):
    st = new_state(store, location="cellar")
    assert engine.attack(st, "длинный меч", "goblin")["ok"]
    second = engine.attack(st, "длинный меч", "rat1")
    assert not second["ok"] and "combat.turn" in second["rule_ids"]


def test_action_surge_gives_extra_action(store):
    st = new_state(store, location="cellar")
    engine.attack(st, "длинный меч", "rat1")
    assert engine.use_feature(st, "action_surge")["ok"]
    assert engine.attack(st, "длинный меч", "rat2")["ok"]
    assert not engine.use_feature(st, "action_surge")["ok"]


def test_unknown_weapon_and_spell_rejected(store):
    st = new_state(store, location="cellar")
    assert not engine.attack(st, "меч +5", "goblin")["ok"]
    wiz = new_state(store, "lira_wizard.json", "cellar")
    res = engine.cast_spell(wiz, "огненный шар", "rat1")
    assert not res["ok"] and "spells.known" in res["rule_ids"]


def test_spell_slots_consumed_and_exhausted(store):
    wiz = new_state(store, "lira_wizard.json", "cellar")
    assert engine.cast_spell(wiz, "волшебная стрела", "goblin")["ok"]
    assert wiz["character"]["spells"]["slots"]["1"] == 1
    wiz["turn"]["actions"] = 1
    engine.cast_spell(wiz, "волшебная стрела", "rat1")
    wiz["turn"]["actions"] = 1
    res = engine.cast_spell(wiz, "усыпление")
    assert not res["ok"] and "spells.slots" in res["rule_ids"]


def test_potion_heals_and_is_consumed(store):
    st = new_state(store)
    st["character"]["hp"]["current"] = 5
    res = engine.use_item(st, "зелье лечения")
    assert res["ok"] and st["character"]["hp"]["current"] > 5
    assert st["character"]["inventory"]["зелье лечения"] == 1


def test_loot_blocked_while_enemies_awake(store):
    st = new_state(store, location="cellar")
    assert not engine.loot(st, "серебряный ключ")["ok"]
    for e in st["world"]["locations"]["cellar"]["enemies"]:
        e["hp"] = 0
    assert engine.loot(st, "серебряный ключ")["ok"]
    assert st["character"]["inventory"]["серебряный ключ"] == 1


def test_movement_rules(store):
    st = new_state(store)
    assert not engine.move(st, "stash")["ok"]  # не соседняя
    assert engine.move(st, "cellar")["ok"]
    assert not engine.move(st, "stash")["ok"]  # враги рядом
    for e in st["world"]["locations"]["cellar"]["enemies"]:
        e["hp"] = 0
    res = engine.move(st, "stash")
    assert not res["ok"] and "заперт" in res["message"]


def test_gm_tools_need_justification(store):
    st = new_state(store)
    assert not engine.grant_item(st, "посох", 1, "")["ok"]
    assert not engine.gm_heal(st, 10, " ")["ok"]


def test_end_turn_enemies_attack_and_reset(store):
    engine.seed(3)
    st = new_state(store, location="cellar")
    engine.attack(st, "длинный меч", "rat1")
    res = engine.end_turn(st)
    assert res["ok"] and st["turn"]["actions"] == 1 and st["turn"]["number"] == 2
    assert len(res["enemy_log"]) >= 2


def test_long_rest_blocked_near_enemies(store):
    st = new_state(store, location="cellar")
    assert not engine.rest(st, "long")["ok"]


def test_begin_turn_resets_out_of_combat(store):
    st = new_state(store)  # стартовая локация без врагов
    st["turn"] = {"number": 3, "actions": 0, "bonus": 0, "attacks_left": 1}
    assert engine.begin_turn(st)
    assert st["turn"]["actions"] == 1 and st["turn"]["bonus"] == 1 and st["turn"]["attacks_left"] == 0


def test_begin_turn_keeps_actions_in_combat(store):
    st = new_state(store, location="cellar")  # бодрствующие враги
    st["turn"] = {"number": 1, "actions": 0, "bonus": 0, "attacks_left": 0}
    assert not engine.begin_turn(st)
    assert st["turn"]["actions"] == 0


def test_begin_turn_resets_after_last_enemy_killed(store):
    st = new_state(store, location="cellar")
    for e in st["world"]["locations"]["cellar"]["enemies"]:
        e["hp"] = 0
    st["turn"]["actions"] = 0
    assert engine.begin_turn(st)
    assert st["turn"]["actions"] == 1
