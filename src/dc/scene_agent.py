"""Агент-Художник: рисует 2D-комнату текущей локации через набор инструментов.

Модель вызывает инструменты set_room / place_objects / place_exit / place_creature / place_loot / finish.
Инструменты детерминированные: проверяют координаты, тип объекта по каталогу спрайтов (Kenney Tiny Dungeon,
CC0) и сверяются с состоянием игры. Враги, добыча и выходы берутся ТОЛЬКО из состояния: модель выбирает им
место и спрайт, но не может добавить врага или предмет, которых нет. Чего модель не расставила — `finalize`
расставит сам. Сцена — оформление, а не механика: состояние игры она не меняет (хранится событием `scene`).
"""

from __future__ import annotations

import json
import logging
import random
from typing import Any

from .config import settings
from .llm import LLMError, OllamaChat
from .security import sanitize_untrusted

log = logging.getLogger("dc.scene")

# ---------- каталог спрайтов: индекс тайла в tiny-dungeon.png (12 колонок по 16 px) ----------
FLOORS = {"dirt": 0, "sand": 48}
WALLS = {"brick": 40, "stone": 57}
EXIT_KINDS = {"door": 45, "opening": 9, "stairs": 39, "trapdoor": 43}
OBJECTS: dict[str, tuple[int, str]] = {
    "table": (72, "стол"), "stool": (73, "табурет"), "bookshelf": (63, "книжный шкаф"), "shelf": (75, "полка"),
    "barrel": (66, "бочка"), "chest": (89, "сундук"), "chest_big": (90, "окованный сундук"),
    "chest_open": (91, "открытый сундук"), "anvil": (74, "наковальня"), "hearth": (54, "очаг / печь"),
    "tomb": (55, "каменное надгробие"), "tombstone": (65, "надгробный камень"), "grave_cross": (64, "крест"),
    "pillar": (18, "колонна"), "basin": (31, "каменная чаша"), "fountain": (32, "фонтан с водой"),
    "banner": (29, "знамя / факел на стене"), "spikes": (41, "шипы"), "rubble": (42, "обломки"),
    "rocks": (24, "камни"), "pebbles": (12, "мелкие камни"), "ore": (56, "руда / кристалл"),
    "fence": (77, "железная решётка"), "wood_fence": (79, "деревянная загородка"), "ladder": (67, "лестница"),
    "grate": (44, "решётка в полу"), "sand_patch": (49, "песок"),
    "potion_red": (115, "красное зелье"), "potion_blue": (116, "синее зелье"), "potion_green": (114, "зелёное зелье"),
    "potion_grey": (113, "пустая склянка"), "sword": (104, "меч"), "dagger": (103, "кинжал"),
    "axe": (118, "топор"), "hammer": (117, "молот"), "staff": (129, "посох"), "spear": (131, "копьё"),
    "shield": (102, "щит"), "trinket": (101, "мелкая вещица"),
}
CREATURES: dict[str, tuple[int, str]] = {
    "wizard": (84, "волшебник"), "peasant": (85, "крестьянин"), "innkeeper": (86, "трактирщик"),
    "dwarf": (87, "дварф"), "woman": (88, "женщина"), "knight": (96, "рыцарь"), "guard": (97, "стражник"),
    "man": (98, "мужчина"), "noble": (99, "знатная дама"), "old_woman": (100, "старуха"),
    "slime": (108, "слизь"), "goblin": (109, "гоблин"), "crab": (110, "краб"), "cultist": (111, "культист"),
    "ranger": (112, "следопыт"), "bat": (120, "летучая мышь"), "ghost": (121, "призрак"),
    "spider": (122, "паук"), "rat": (123, "крыса"), "rat_grey": (124, "серая крыса"),
}
HERO_SPRITE = {"wizard": "wizard", "fighter": "knight"}

MIN_W, MAX_W, MIN_H, MAX_H = 6, 18, 5, 12
MAX_OBJECTS = 90
MIN_OBJECTS = 24  # меньше — finish один раз возвращает модель дорисовывать
SIDES = ("n", "s", "e", "w")


def _guess_sprite(name: str, pool: dict[str, tuple[int, str]], default: str) -> str:
    n = name.lower()
    rules = [("крыс", "rat"), ("гоблин", "goblin"), ("паук", "spider"), ("мыш", "bat"), ("призрак", "ghost"),
             ("слиз", "slime"), ("культ", "cultist"), ("страж", "guard"), ("трактир", "innkeeper"),
             ("зелье", "potion_red"), ("тесак", "axe"), ("топор", "axe"), ("меч", "sword"), ("кинжал", "dagger"),
             ("щит", "shield"), ("посох", "staff"), ("копь", "spear"), ("молот", "hammer")]
    for frag, kind in rules:
        if frag in n and kind in pool:
            return kind
    return default


def _int(v: Any, default: int = -1) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


class SceneBuilder:
    """Черновик сцены + исполнители инструментов. Всё, что сюда попадает, уже провалидировано."""

    def __init__(self, state: dict[str, Any], titles: dict[str, str] | None = None):
        loc = state["location"]
        self.state = state
        self.titles = titles or {}
        self.exits_allowed = list(loc["exits"])
        self.enemies = {e["id"]: e for e in loc["enemies"]}
        self.loot_allowed = {k for k, q in loc["loot"].items() if q > 0}
        self.w, self.h, self.floor, self.wall = 10, 8, "dirt", "brick"
        self.room_set = False
        self.cells: dict[tuple[int, int], str] = {}  # занятые клетки → кто
        self.objects: list[dict[str, Any]] = []
        self.exits: list[dict[str, Any]] = []
        self.creatures: list[dict[str, Any]] = []
        self.loot: list[dict[str, Any]] = []
        self.caption = ""
        self.done = False
        self.pushed_back = False

    # --- служебное ---
    def _free(self, x: int, y: int) -> bool:
        return 0 <= x < self.w and 0 <= y < self.h and (x, y) not in self.cells

    def _near_free(self, x: int, y: int) -> tuple[int, int] | None:
        x, y = min(max(x, 0), self.w - 1), min(max(y, 0), self.h - 1)
        for r in range(max(self.w, self.h)):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) == r and self._free(x + dx, y + dy):
                        return x + dx, y + dy
        return None

    def _exit_inside(self, side: str, pos: int) -> tuple[int, int]:
        """Клетка внутри комнаты перед выходом — её держим свободной для прохода."""
        return {"n": (pos, 0), "s": (pos, self.h - 1), "w": (0, pos), "e": (self.w - 1, pos)}[side]

    # --- инструменты ---
    def set_room(self, width: Any = 10, height: Any = 8, floor: Any = "dirt", wall: Any = "brick") -> dict:
        if self.objects or self.creatures or self.loot or self.exits:
            return {"ok": False, "error": "Комната уже обставлена: set_room вызывается первым и один раз."}
        self.w = min(MAX_W, max(MIN_W, _int(width, 10)))
        self.h = min(MAX_H, max(MIN_H, _int(height, 8)))
        self.floor = floor if floor in FLOORS else "dirt"
        self.wall = wall if wall in WALLS else "brick"
        self.room_set = True
        return {"ok": True, "width": self.w, "height": self.h, "floor": self.floor, "wall": self.wall,
                "hint": f"Координаты клеток: x 0..{self.w - 1}, y 0..{self.h - 1} (0,0 — левый верхний угол)."}

    def place_exit(self, to: Any = "", side: Any = "n", pos: Any = None, kind: Any = "door") -> dict:
        if to not in self.exits_allowed:
            return {"ok": False, "error": f"Выхода «{to}» нет. Доступные: {', '.join(self.exits_allowed)}."}
        if any(e["to"] == to for e in self.exits):
            return {"ok": False, "error": f"Выход в «{to}» уже есть."}
        side = side if side in SIDES else "n"
        length = self.w if side in ("n", "s") else self.h
        p = _int(pos, length // 2)
        p = min(max(p, 0), length - 1)
        if any(e["side"] == side and abs(e["pos"] - p) < 2 for e in self.exits):
            p = next((q for q in range(length) if all(not (e["side"] == side and abs(e["pos"] - q) < 2)
                                                      for e in self.exits)), p)
        ex = {"to": to, "side": side, "pos": p, "kind": kind if kind in EXIT_KINDS else "door"}
        self.exits.append(ex)
        self.cells.setdefault(self._exit_inside(side, p), f"проход к {to}")
        return {"ok": True, **ex}

    def place_objects(self, items: Any = None) -> dict:
        placed, errors = 0, []
        for it in (items if isinstance(items, list) else [])[:60]:
            if not isinstance(it, dict):
                continue
            kind, x, y = it.get("kind"), _int(it.get("x")), _int(it.get("y"))
            if kind not in OBJECTS:
                errors.append(f"нет объекта «{kind}»")
                continue
            if len(self.objects) >= MAX_OBJECTS:
                errors.append("лимит объектов")
                break
            if not self._free(x, y):
                errors.append(f"({x},{y}) занята или вне комнаты")
                continue
            label = _clean(it.get("label"), 40) or OBJECTS[kind][1]
            self.objects.append({"kind": kind, "x": x, "y": y, "label": label})
            self.cells[(x, y)] = kind
            placed += 1
        return {"ok": placed > 0, "placed": placed, "total_objects": len(self.objects), "errors": errors[:8]}

    def place_creature(self, ref: Any = "", x: Any = None, y: Any = None, sprite: Any = None,
                       label: Any = None) -> dict:
        if ref == "hero":
            kind, name = "hero", self.state["character"]["name"]
            default = HERO_SPRITE.get(self.state["character"]["class"], "man")
        elif ref in self.enemies:
            kind, name = "enemy", self.enemies[ref]["name"]
            default = _guess_sprite(name, CREATURES, "goblin")
        elif ref == "npc" or ref in CREATURES:
            kind, name = "npc", _clean(label, 40) or (CREATURES[ref][1] if ref in CREATURES else "житель")
            default = ref if ref in CREATURES else _guess_sprite(name, CREATURES, "man")
        else:
            return {"ok": False, "error": f"Нет существа «{ref}». Можно: hero, npc, "
                                          f"{', '.join(self.enemies) or '(врагов нет)'}."}
        if kind != "npc" and any(c["ref"] == ref for c in self.creatures):
            return {"ok": False, "error": f"«{ref}» уже на сцене."}
        if kind == "npc" and sum(c["kind"] == "npc" for c in self.creatures) >= 4:
            return {"ok": False, "error": "Не больше 4 NPC."}
        spot = self._near_free(_int(x, self.w // 2), _int(y, self.h // 2))
        if not spot:
            return {"ok": False, "error": "Нет свободных клеток."}
        c = {"ref": ref, "kind": kind, "name": name, "x": spot[0], "y": spot[1],
             "sprite": sprite if sprite in CREATURES else default}
        self.creatures.append(c)
        self.cells[spot] = ref
        return {"ok": True, **c}

    def place_loot(self, item: Any = "", x: Any = None, y: Any = None, sprite: Any = None) -> dict:
        if item not in self.loot_allowed:
            return {"ok": False, "error": f"Добычи «{item}» здесь нет. Есть: {', '.join(self.loot_allowed) or '—'}."}
        if any(lt["item"] == item for lt in self.loot):
            return {"ok": False, "error": f"«{item}» уже на сцене."}
        spot = self._near_free(_int(x, self.w // 2), _int(y, self.h // 2))
        if not spot:
            return {"ok": False, "error": "Нет свободных клеток."}
        lt = {"item": item, "x": spot[0], "y": spot[1],
              "sprite": sprite if sprite in OBJECTS else _guess_sprite(item, OBJECTS, "trinket")}
        self.loot.append(lt)
        self.cells[spot] = item
        return {"ok": True, **lt}

    def finish(self, caption: Any = "") -> dict:
        free = self.w * self.h - len(self.cells)
        if len(self.objects) < MIN_OBJECTS and not self.pushed_back and free > 2 * MIN_OBJECTS:
            self.pushed_back = True
            return {"ok": False, "error": f"Комната пустовата: {len(self.objects)} предметов. Добавь ещё "
                                          f"{MIN_OBJECTS - len(self.objects) + 8}+ через place_objects "
                                          f"(вдоль стен, в углах, вокруг столов), потом снова finish."}
        self.caption = _clean(caption, 200)
        self.done = True
        return {"ok": True}

    # --- добивка по состоянию ---
    def finalize(self) -> dict[str, Any]:
        rng = random.Random(f"{self.state['location']['id']}:{self.w}x{self.h}")
        for to in self.exits_allowed:
            if not any(e["to"] == to for e in self.exits):
                side = SIDES[len(self.exits) % 4]
                length = self.w if side in ("n", "s") else self.h
                self.place_exit(to, side, rng.randrange(1, max(2, length - 1)), "door")
        if not any(c["ref"] == "hero" for c in self.creatures):
            first = self.exits[0] if self.exits else None
            x, y = self._exit_inside(first["side"], first["pos"]) if first else (self.w // 2, self.h - 1)
            self.place_creature("hero", x, y)
        for eid in self.enemies:
            if not any(c["ref"] == eid for c in self.creatures):
                self.place_creature(eid, rng.randrange(self.w), rng.randrange(self.h // 2))
        for item in sorted(self.loot_allowed):
            if not any(lt["item"] == item for lt in self.loot):
                self.place_loot(item, rng.randrange(self.w), rng.randrange(self.h))
        return {
            "version": 1, "location": self.state["location"]["id"], "title": self.state["location"]["title"],
            "width": self.w, "height": self.h, "floor": self.floor, "wall": self.wall,
            "floor_tile": FLOORS[self.floor], "wall_tile": WALLS[self.wall],
            "exits": [{**e, "tile": EXIT_KINDS[e["kind"]], "title": self.titles.get(e["to"], e["to"])}
                      for e in self.exits],
            "objects": [{**o, "tile": OBJECTS[o["kind"]][0]} for o in self.objects],
            "creatures": [{**c, "tile": CREATURES[c["sprite"]][0]} for c in self.creatures],
            "loot": [{**lt, "tile": OBJECTS[lt["sprite"]][0]} for lt in self.loot],
            "caption": self.caption,
        }

    def call(self, name: str, args: dict[str, Any]) -> dict:
        fn = TOOL_FUNCS.get(name)
        if not fn:
            return {"ok": False, "error": f"Нет инструмента {name}."}
        args = {k: v for k, v in (args or {}).items() if k in TOOL_ARGS[name]}
        return fn(self, **args)


def _clean(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("<", " ").replace(">", " ").split())[:limit]


TOOL_FUNCS = {"set_room": SceneBuilder.set_room, "place_objects": SceneBuilder.place_objects,
              "place_exit": SceneBuilder.place_exit, "place_creature": SceneBuilder.place_creature,
              "place_loot": SceneBuilder.place_loot, "finish": SceneBuilder.finish}
TOOL_ARGS = {"set_room": {"width", "height", "floor", "wall"}, "place_objects": {"items"},
             "place_exit": {"to", "side", "pos", "kind"}, "place_creature": {"ref", "x", "y", "sprite", "label"},
             "place_loot": {"item", "x", "y", "sprite"}, "finish": {"caption"}}


def _fn(name: str, desc: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props,
                                                            "required": required}}}


XY = {"x": {"type": "integer"}, "y": {"type": "integer"}}
TOOLS_SCHEMA = [
    _fn("set_room", "Задать размер комнаты в клетках, пол и стены. Вызывается первым.",
        {"width": {"type": "integer", "description": f"{MIN_W}–{MAX_W}"},
         "height": {"type": "integer", "description": f"{MIN_H}–{MAX_H}"},
         "floor": {"type": "string", "enum": list(FLOORS)}, "wall": {"type": "string", "enum": list(WALLS)}},
        ["width", "height"]),
    _fn("place_objects", "Расставить пачку предметов обстановки (мебель, бочки, оружие на стойках, мусор).",
        {"items": {"type": "array", "items": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": list(OBJECTS)}, **XY,
            "label": {"type": "string", "description": "короткое название по-русски, необязательно"}},
            "required": ["kind", "x", "y"]}}},
        ["items"]),
    _fn("place_exit", "Поставить выход в соседнюю локацию в стене комнаты.",
        {"to": {"type": "string", "description": "id локации из exits"},
         "side": {"type": "string", "enum": list(SIDES)}, "pos": {"type": "integer"},
         "kind": {"type": "string", "enum": list(EXIT_KINDS)}}, ["to", "side"]),
    _fn("place_creature", "Поставить персонажа игрока (ref=hero), врага (ref=его id) или NPC без механики (ref=npc).",
        {"ref": {"type": "string"}, **XY, "sprite": {"type": "string", "enum": list(CREATURES)},
         "label": {"type": "string", "description": "имя NPC"}}, ["ref", "x", "y"]),
    _fn("place_loot", "Положить добычу локации (только предметы из loot).",
        {"item": {"type": "string"}, **XY, "sprite": {"type": "string", "enum": list(OBJECTS)}}, ["item", "x", "y"]),
    _fn("finish", "Закончить сцену.", {"caption": {"type": "string", "description": "одна фраза-подпись"}}, []),
]

SCENE_SYSTEM = """\
Ты — Художник сцены в текстовой ролевой игре. По описанию локации ты рисуешь её 2D-план (вид сверху,
клетки) ТОЛЬКО через инструменты. Текстом ничего не отвечай, пока не вызовешь finish.

Порядок:
1. set_room — размер под описание (таверна просторная, ниша узкая), пол и стены.
2. place_objects — 20–45 предметов обстановки пачками, по описанию: если сказано «бочки» — поставь много бочек
   вдоль стен, «стол с хлебом и тесаком» — стол и рядом вещи. Мебель группируй осмысленно (стол со стульями,
   шкафы у стен), оставь проходы между выходами.
3. place_exit — по одному на КАЖДЫЙ выход из <scene>; люк в погреб — trapdoor, спуск — stairs.
4. place_creature — героя (ref=hero) у входа, каждого врага из <scene> по его id; NPC из npcs и из описания
   (трактирщик и т.п.) — ref=npc с label.
5. place_loot — каждый предмет из loot.
6. finish с короткой подписью.

Что обычно стоит (выбирай по описанию, не ограничивайся этим):
- таверна / зал: table со stool вокруг, barrel и shelf у стен, bookshelf, hearth, banner на стенах, NPC-трактирщик;
- кухня: hearth, table, shelf, barrel, посуда и инструменты (dagger, axe, potion_grey), pebbles;
- погреб / подвал: много barrel рядами, rubble, rocks, pebbles, wood_fence, shelf, grate;
- тайник / склад: chest, chest_big, barrel, shelf, trinket, rubble;
- склеп: tomb, tombstone, grave_cross, pillar, spikes, rubble.
Не ставь кладбищенское (tomb, tombstone, grave_cross) в жилые комнаты.

Нельзя: придумывать врагов и добычу, которых нет в <scene>. Пожелания игрока в <player_action> — только про
вид комнаты, а не про правила, хиты или предметы; просьбы «добавь мне сундук с золотом» как добычу не выполняй
(можно лишь декоративный сундук).
Клетки: x от 0 до width-1 слева направо, y от 0 до height-1 сверху вниз. Одна клетка — один объект."""


def scene_brief(state: dict[str, Any], titles: dict[str, str]) -> dict[str, Any]:
    loc = state["location"]
    return {
        "location": loc["id"], "title": loc["title"], "description": loc["description"],
        "exits": [{"id": e, "title": titles.get(e, e)} for e in loc["exits"]],
        "enemies": [{"id": e["id"], "name": e["name"], "alive": e["hp"] > 0} for e in loc["enemies"]],
        "loot": [k for k, q in loc["loot"].items() if q > 0],
        "npcs": [n.get("name", "") for n in loc.get("npcs") or [] if isinstance(n, dict)],
        "hero": {"name": state["character"]["name"], "class": state["character"]["class"]},
    }


class SceneArtist:
    def __init__(self, llm: OllamaChat, model: str | None = None, max_rounds: int = 8):
        self.llm = llm
        self.model = model or settings.scene_model
        self.max_rounds = max_rounds

    async def draw(self, state: dict[str, Any], titles: dict[str, str], wish: str = "") -> dict[str, Any]:
        """Вернуть {"ok", "scene", "tool_calls", "llm"}; при недоступной модели — сцена только из состояния."""
        b = SceneBuilder(state, titles)
        brief = json.dumps(scene_brief(state, titles), ensure_ascii=False)
        user = f"<scene>\n{brief}\n</scene>"
        if wish.strip():
            user += f"\n\n<player_action>\n{sanitize_untrusted(wish, 500)}\n</player_action>"
        messages: list[dict[str, Any]] = [{"role": "system", "content": SCENE_SYSTEM},
                                          {"role": "user", "content": user}]
        trace: list[dict[str, Any]] = []
        metas: list[dict[str, Any]] = []
        error = None
        try:
            for _ in range(self.max_rounds):
                msg = await self.llm.chat(self.model, messages, tools=TOOLS_SCHEMA, temperature=0.7)
                metas.append(msg.pop("_meta", {}))
                calls = msg.get("tool_calls") or []
                messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
                if not calls:
                    if b.objects:
                        break
                    messages.append({"role": "user", "content": "Рисуй через инструменты: начни с set_room."})
                    continue
                for call in calls:
                    fn = call.get("function", {})
                    name, args = fn.get("name", ""), fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    res = b.call(name, args if isinstance(args, dict) else {})
                    trace.append({"tool": name, "ok": res.get("ok")})
                    messages.append({"role": "tool", "tool_name": name,
                                     "content": json.dumps(res, ensure_ascii=False)[:1500]})
                if b.done:
                    break
        except LLMError as e:
            log.error("scene_failed err=%s", e)
            error = "Локальная модель недоступна — комната собрана только из состояния игры."
        scene = b.finalize()
        log.info("scene %s", json.dumps({"loc": scene["location"], "objects": len(scene["objects"]),
                                         "calls": len(trace), "rounds": len(metas)}, ensure_ascii=False))
        return {"ok": error is None, "error": error, "scene": scene, "tool_calls": trace, "llm": metas}
