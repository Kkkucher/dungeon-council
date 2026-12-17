import json

from dc import engine
from dc.llm import LLMError
from dc.scene_agent import MAX_H, MAX_W, SceneArtist, SceneBuilder
from dc.store import Store


def cellar_state(tmp_path):
    s = Store(tmp_path / "s.sqlite3")
    st = s.load(s.create_campaign("t", "lira_wizard.json", "drunken_goose.json"))
    st["location"] = "cellar"
    return engine.public_state(st)


TITLES = {"hall": "Общий зал", "kitchen": "Кухня", "stash": "Тайник"}


def cells(scene):
    return [(o["x"], o["y"]) for key in ("objects", "creatures", "loot") for o in scene[key]]


def test_tools_validate_catalog_bounds_and_state(tmp_path):
    b = SceneBuilder(cellar_state(tmp_path))
    assert b.set_room(99, 1, "lava", "glass")["width"] == MAX_W
    assert (b.h, b.floor, b.wall) == (5, "dirt", "brick")
    res = b.place_objects([{"kind": "barrel", "x": 0, "y": 0}, {"kind": "barrel", "x": 0, "y": 0},
                           {"kind": "dragon_hoard", "x": 1, "y": 1}, {"kind": "table", "x": 500, "y": 1},
                           "мусор", {"kind": "table", "x": 2, "y": 2, "label": "<b>стол</b>"}])
    assert res["placed"] == 2 and len(res["errors"]) == 3
    assert "<" not in b.objects[1]["label"]
    assert not b.set_room(8, 8)["ok"]  # после расстановки размер не меняется
    # враги, выходы и добыча — только из состояния
    assert not b.place_creature("dragon", 1, 1)["ok"]
    assert not b.place_loot("мешок золота", 1, 1)["ok"]
    assert not b.place_exit("tavern_roof", "n")["ok"]
    assert b.place_creature("goblin", 0, 0)["ok"]  # занятая клетка — ставит рядом
    assert not b.place_creature("goblin", 3, 3)["ok"]
    assert b.place_exit("hall", "n", 4, "stairs")["ok"] and not b.place_exit("hall", "s")["ok"]


def test_finalize_places_everything_from_state(tmp_path):
    st = cellar_state(tmp_path)
    b = SceneBuilder(st)
    b.set_room(10, 7)
    scene = b.finalize()
    assert {e["to"] for e in scene["exits"]} == {"hall", "kitchen", "stash"}
    refs = {c["ref"] for c in scene["creatures"]}
    assert refs == {"hero", "rat1", "rat2", "goblin"}
    assert {lt["item"] for lt in scene["loot"]} == set(st["location"]["loot"])
    assert len(cells(scene)) == len(set(cells(scene)))  # одна клетка — один объект
    assert all(0 <= x < scene["width"] and 0 <= y < scene["height"] for x, y in cells(scene))
    hero = next(c for c in scene["creatures"] if c["ref"] == "hero")
    assert hero["sprite"] == "wizard" and isinstance(hero["tile"], int)
    rat = next(c for c in scene["creatures"] if c["ref"] == "rat1")
    assert rat["sprite"] == "rat" and rat["kind"] == "enemy"
    assert scene["height"] <= MAX_H


class ScriptedLLM:
    """Отдаёт заранее заданные tool_calls по раундам, как это делает Ollama."""

    def __init__(self, rounds, fail=False):
        self.rounds, self.fail, self.seen = list(rounds), fail, []

    async def chat(self, model, messages, **kw):
        self.seen.append(messages[-1])
        if self.fail:
            raise LLMError("down")
        calls = self.rounds.pop(0) if self.rounds else []
        return {"role": "assistant", "content": "", "_meta": {},
                "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]}


async def test_artist_runs_tool_loop(tmp_path):
    llm = ScriptedLLM([
        [("set_room", {"width": 12, "height": 8, "floor": "dirt", "wall": "stone"})],
        [("place_objects", {"items": [{"kind": "barrel", "x": x, "y": y} for x in range(12) for y in (0, 7)]}),
         ("place_creature", {"ref": "rat1", "x": 5, "y": 4, "sprite": "rat_grey"}),
         ("place_creature", {"ref": "мой_дракон", "x": 1, "y": 1}),
         ("place_exit", {"to": "hall", "side": "w", "pos": 3, "kind": "stairs"})],
        [("finish", json.dumps({"caption": "Сырой погреб"}))],
    ])
    res = await SceneArtist(llm, "m").draw(cellar_state(tmp_path), TITLES, wish="побольше бочек")
    sc = res["scene"]
    assert res["ok"] and sc["wall"] == "stone" and sc["caption"] == "Сырой погреб"
    assert sum(o["kind"] == "barrel" for o in sc["objects"]) == 24
    assert next(c for c in sc["creatures"] if c["ref"] == "rat1")["sprite"] == "rat_grey"
    assert "мой_дракон" not in {c["ref"] for c in sc["creatures"]}
    assert {e["to"] for e in sc["exits"]} == {"hall", "kitchen", "stash"}
    assert any(t == {"tool": "place_creature", "ok": False} for t in res["tool_calls"])
    assert "<player_action>" in llm.seen[0]["content"]


async def test_artist_without_model_still_draws_state(tmp_path):
    res = await SceneArtist(ScriptedLLM([], fail=True), "m").draw(cellar_state(tmp_path), TITLES)
    assert not res["ok"] and res["error"]
    assert {c["ref"] for c in res["scene"]["creatures"]} == {"hero", "rat1", "rat2", "goblin"}


def test_finish_pushes_back_once_when_empty_and_npc_by_sprite(tmp_path):
    b = SceneBuilder(cellar_state(tmp_path))
    b.set_room(14, 10)
    b.place_objects([{"kind": "barrel", "x": 0, "y": 0}])
    assert not b.finish("пусто")["ok"] and not b.done
    assert b.finish("всё равно")["ok"] and b.done
    npc = b.place_creature("innkeeper", 5, 5, label="Трактирщик Ольм")
    assert npc["ok"] and npc["kind"] == "npc" and npc["sprite"] == "innkeeper"
