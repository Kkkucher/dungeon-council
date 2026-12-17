import pytest

from dc import content

# 27 очков point-buy: 10→2, 14→7, 13→5, 14→7, 12→4, 10→2.
ABILITIES = {"str": 10, "dex": 14, "con": 13, "int": 14, "wis": 12, "cha": 10}


def test_build_hero_computes_ac_and_hp():
    h = content.build_hero("Гарри", "wizard", 3, ABILITIES)
    assert h["class"] == "wizard"
    assert h["ac"] == 12  # волшебник 10 + ЛВК(14 → +2)
    assert h["hp"]["max"] == 17  # 6 + (3-1)*4 + 3*1 (ТЕЛ 13 → +1)
    assert h["hp"]["current"] == 17
    assert "кинжал" in h["weapons"]
    assert h["spells"]["known"]


def test_build_hero_rejects_unknown_class():
    with pytest.raises(ValueError):
        content.build_hero("Бард", "bard", 1, ABILITIES)


def test_build_hero_rejects_point_buy_over_budget():
    god = {"str": 15, "dex": 15, "con": 15, "int": 15, "wis": 15, "cha": 15}  # 54 очка
    with pytest.raises(ValueError):
        content.build_hero("Бог", "fighter", 1, god)


def test_build_hero_rejects_out_of_range_score():
    with pytest.raises(ValueError):
        content.build_hero("Х", "fighter", 1, {"str": 18, "dex": 8, "con": 8, "int": 8, "wis": 8, "cha": 8})


def test_save_custom_hero_appears_in_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(content, "CUSTOM_HEROES_DIR", tmp_path / "chars")
    content.reload()
    try:
        h = content.build_hero("Тень-Тест", "rogue", 2, ABILITIES)
        hid = content.save_custom_hero(h)
        assert hid in content.heroes()
        assert content.heroes()[hid].name == "Тень-Тест"
    finally:
        content.reload()
