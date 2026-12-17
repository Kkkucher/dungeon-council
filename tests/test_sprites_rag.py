from dc.scene_agent import CREATURES, OBJECTS, SceneBuilder, tools_schema
from dc.sprites import SpriteIndex, load_catalog


def test_catalog_has_descriptions_and_valid_tiles():
    cat = load_catalog()
    assert len(cat) >= 80
    for s in cat.values():
        assert s.name and s.tags and all(0 <= t < 132 for row in s.tiles for t in row)
        assert len({len(r) for r in s.tiles}) == 1  # прямоугольная фигура
    assert OBJECTS["cage"].w == 3 and OBJECTS["cage"].h == 3


async def test_bm25_picks_relevant_sprites():
    idx = SpriteIndex()
    top = [s.id for s in await idx.select("Сырой погреб с бочками эля и крысами", {"object"}, 5)]
    assert "barrel" in top and idx.mode == "bm25"
    crypt = [s.id for s in await idx.select("склеп с саркофагами и могилами", {"object"}, 5)]
    assert {"tomb", "tombstone"} & set(crypt)


class FakeEmbedder:
    """Вектор = мешок ключевых слов: проверяем косинусный поиск и кэш без сети."""
    name = "fake"
    WORDS = ("бочк", "склеп", "мост", "клетк", "кузн")

    def __init__(self):
        self.calls = 0

    async def embed(self, texts):
        self.calls += 1
        return [[float(w in t.lower()) + 0.01 for w in self.WORDS] for t in texts]


async def test_vector_search_and_cache(tmp_path, monkeypatch):
    import dc.sprites as sp
    monkeypatch.setattr(sp, "CACHE_DIR", tmp_path)
    emb = FakeEmbedder()
    idx = SpriteIndex(emb)
    top = await idx.select("старые деревянные мостки на причале", {"object"}, 3)
    assert idx.mode == "vector:fake" and "planks" in [s.id for s in top]
    first_calls = emb.calls
    idx2 = SpriteIndex(emb)
    await idx2.select("кузница", {"object"}, 3)
    assert emb.calls == first_calls + 1  # описания взяты из кэша, эмбеддится только запрос


async def test_vector_failure_falls_back_to_bm25():
    class Broken:
        name = "broken"

        async def embed(self, texts):
            raise RuntimeError("нет сети")

    idx = SpriteIndex(Broken())
    top = await idx.select("бочки", {"object"}, 3)
    assert idx.mode == "bm25" and top


def test_multitile_object_occupies_cells(tmp_path):
    from dc import engine
    from dc.store import Store
    s = Store(tmp_path / "m.sqlite3")
    st = engine.public_state(s.load(s.create_campaign("t", "lira_wizard.json", "drunken_goose.json")))
    b = SceneBuilder(st)
    b.set_room(8, 6)
    assert b.place_objects([{"kind": "cage", "x": 0, "y": 0}])["placed"] == 1
    assert b.place_objects([{"kind": "barrel", "x": 2, "y": 2}])["placed"] == 0  # внутри клетки
    assert b.place_objects([{"kind": "cage", "x": 6, "y": 0}])["placed"] == 0  # не влезает по ширине
    sc = b.finalize()
    assert sc["objects"][0]["tiles"][1][1] == 82


def test_schema_enum_shrinks_to_selection():
    full = tools_schema()
    small = tools_schema(["barrel", "table"], ["rat"])
    enum = small[1]["function"]["parameters"]["properties"]["items"]["items"]["properties"]["kind"]["enum"]
    assert enum == ["barrel", "table"]
    import json
    assert len(json.dumps(small, ensure_ascii=False)) < len(json.dumps(full, ensure_ascii=False)) * 0.8
    assert set(CREATURES) >= {"rat", "goblin"}
