from dc import content
from dc.models import Scenario


def test_all_content_is_valid():
    assert content.validate_all() == []


def test_catalog_has_four_heroes_and_two_scenarios():
    catalog = content.catalog()
    ids = [h["id"] for h in catalog["heroes"]]
    assert ids == ["bram", "lira", "ten", "agnes"]
    assert [s["id"] for s in catalog["scenarios"]] == ["missing_sister", "stolen_grimoire"]
    for scenario in catalog["scenarios"]:
        assert set(scenario["difficulty"]) == set(ids)


def test_every_scenario_start_is_safe():
    for sc in content.scenarios().values():
        start = sc.locations[sc.start]
        assert not [e for e in start.enemies if e.hp > 0]


def test_rules_cover_new_mechanics():
    from dc.rules import get

    for rule_id in ("features.sneak-attack", "features.cunning-action", "features.channel-divinity",
                    "spells.sacred-flame", "spells.cure-wounds", "spells.healing-word", "spells.guiding-bolt",
                    "combat.ranged", "items.greater-healing-potion"):
        assert get(rule_id) is not None, rule_id


def test_generated_world_schema_roundtrip(tmp_path):
    world = content.scenario("stolen_grimoire")
    world["id"] = "test_world"
    Scenario.model_validate(world)
    assert len(world["locations"]) == 7

def test_every_scenario_has_map_rectangles():
    for sc in content.scenarios().values():
        for lid, rect in sc.layout.items():
            assert lid in sc.locations
            assert {"x", "y", "w", "h"} <= set(rect), (sc.id, lid)
            assert rect["w"] > 0 and rect["h"] > 0, (sc.id, lid)


def test_rag_corpus_is_multisource():
    from dc import rules

    assert rules.doc_count() >= 10  # минимум 10 документов
    goblin = rules.doc_index().search("гоблин", k=3)
    assert any(d.source == "bestiary" for d in goblin)
    fireball = rules.doc_index().search("огненный шар", k=3)
    assert any(d.source == "spells" for d in fireball)
    stash = rules.doc_index().search("тайник контрабандистов", k=3)
    assert any(d.source == "locations" for d in stash)
