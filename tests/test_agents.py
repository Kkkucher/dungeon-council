from dc import agents


def test_arbiter_has_no_gm_mutation_tools():
    assert not (agents.ARBITER_TOOLS & agents.GM_TOOLS)
    for t in ("grant_item", "gm_heal", "gm_damage"):
        assert t not in agents.ARBITER_TOOLS


def test_arbiter_keeps_action_read_and_dice_tools():
    assert "attack" in agents.ARBITER_TOOLS
    assert "get_state" in agents.ARBITER_TOOLS
    assert "roll_dice" in agents.ARBITER_TOOLS


def test_baseline_uses_same_tools_as_arbiter():
    assert agents.SINGLE_AGENT_TOOLS == agents.ARBITER_TOOLS


def test_narrator_has_no_tools():
    assert agents.NARRATOR_TOOLS == set()
