"""FastAPI: REST + SSE для веб-клиента и раздача статики. Запуск: `make run` → http://127.0.0.1:8300"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import content, engine, rules
from . import profile as profile_mod
from .config import ROOT, settings
from .factory import build_gm, build_worldgen, load_object
from .llm import OllamaChat, OllamaEmbedder
from .models import Scenario
from .scene_agent import SceneArtist
from .sprites import SpriteIndex
from .store import Store
from .tools_client import EngineTools
from .ui_agent import MAX_DESCRIPTION_LEN, UIDesigner, default_layout, sanitize_layout

LOG_DIR = ROOT / "var" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='{"ts":"%(asctime)s","lvl":"%(levelname)s","logger":"%(name)s","msg":%(message)r}',
    handlers=[logging.StreamHandler(), logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8")],
)
log = logging.getLogger("dc.api")

WEB = Path(__file__).parent / "web"
WORLDS = ROOT / "var" / "worlds"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = Store(settings.db_path)
    app.state.locks = {}
    if settings.mcp_inmemory:
        from . import mcp_server

        mcp_server._store = app.state.store
    tools_ctx = EngineTools(in_memory=settings.mcp_inmemory)
    tools = await tools_ctx.__aenter__()
    app.state.tools_ctx = tools_ctx
    app.state.gm = build_gm(app.state.store, tools)
    # Оформитель использует тот же LLM-клиент, что и мастер (облако DeepSeek при KOSTYL_API_KEY,
    # иначе локальная Ollama); ядро не импортирует облачные модули напрямую.
    gm_llm = getattr(app.state.gm, "llm", None)
    app.state.ui_llm = gm_llm if gm_llm is not None else OllamaChat()
    app.state.ui = UIDesigner(app.state.ui_llm)
    app.state.artist_llm = None
    if settings.scene_chat_impl:
        try:
            obj = load_object(settings.scene_chat_impl)
            app.state.artist_llm = obj() if isinstance(obj, type) else obj
        except Exception as e:  # noqa: BLE001 — без отдельного клиента Художник работает на клиенте мастера
            log.warning("artist_llm_unavailable: %s", e)
    embedder = None
    if settings.embed_impl == "ollama":
        embedder = OllamaEmbedder()
    elif settings.embed_impl:
        try:
            obj = load_object(settings.embed_impl)
            embedder = obj() if isinstance(obj, type) else obj
        except Exception as e:  # noqa: BLE001 — без эмбеддера RAG по спрайтам работает на BM25
            log.warning("embedder_unavailable: %s", e)
    app.state.artist = SceneArtist(app.state.artist_llm or app.state.ui_llm, index=SpriteIndex(embedder))
    try:
        app.state.worldgen = build_worldgen()
        app.state.worldgen_error = None
    except Exception as e:  # noqa: BLE001 — генератор мира не обязателен для запуска
        log.warning("worldgen_unavailable: %s", e)
        app.state.worldgen = None
        app.state.worldgen_error = str(e)
    log.info("started gm=%s worldgen=%s", app.state.gm.describe(),
             app.state.worldgen.describe() if app.state.worldgen else "static")
    try:
        yield
    finally:
        llm = getattr(app.state.gm, "llm", None)
        if llm is not None and hasattr(llm, "aclose"):
            await llm.aclose()
        ui_llm = getattr(app.state, "ui_llm", None)
        if ui_llm is not None and ui_llm is not llm and hasattr(ui_llm, "aclose"):
            await ui_llm.aclose()
        artist_llm = getattr(app.state, "artist_llm", None)
        if artist_llm is not None and hasattr(artist_llm, "aclose"):
            await artist_llm.aclose()
        await tools_ctx.__aexit__(None, None, None)


app = FastAPI(title="Dungeon Council", version="0.2.0", lifespan=lifespan)
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"])

app.mount("/static", StaticFiles(directory=WEB), name="static")


class NewCampaign(BaseModel):
    name: str = Field("", max_length=80)
    hero: str = Field(..., min_length=1, max_length=40)
    scenario: str | None = Field(None, max_length=40)
    brief: str | None = Field(None, max_length=2000)
    mode: Literal["multi", "single"] = "multi"


class TurnIn(BaseModel):
    action: str = Field(..., min_length=1, max_length=2000)
    mode: Literal["multi", "single"] = "multi"


class FactIn(BaseModel):
    fact: str = Field(..., min_length=1, max_length=500)


class ProfileIn(BaseModel):
    name: str = Field("", max_length=80)
    notes: list[str] = Field(default_factory=list)


class WorldBrief(BaseModel):
    brief: str = Field(..., min_length=10, max_length=2000)
    hero: str = "bram"


class UIRequest(BaseModel):
    description: str = Field(..., min_length=1, max_length=MAX_DESCRIPTION_LEN)


class NewHero(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    hero_class: Literal["fighter", "wizard", "rogue", "cleric"] = Field(..., alias="class")
    level: int = Field(1, ge=1, le=5)
    abilities: dict[str, int]  # point-buy 8–15, сумма очков ≤ 27


# ---------- служебное ----------
_STATIC_REF = re.compile(r'(/static/[\w./-]+\.(?:css|js))(?=")')


@app.get("/")
def index() -> HTMLResponse:
    """index.html с версией у каждого CSS/JS: после выкатки браузер не возьмёт старый файл из кэша."""
    html = (WEB / "index.html").read_text(encoding="utf-8")

    def versioned(m: re.Match[str]) -> str:
        path = WEB / m.group(1).removeprefix("/static/")
        try:
            return f"{m.group(1)}?v={int(path.stat().st_mtime)}"
        except OSError:
            return m.group(1)

    return HTMLResponse(_STATIC_REF.sub(versioned, html), headers={"Cache-Control": "no-cache"})


@app.middleware("http")
async def revalidate_static(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        # с ?v= файл неизменяем; без версии — браузер обязан перепроверить (ETag), а не брать старый из кэша
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if "v" in request.query_params
                                             else "no-cache")
    return response


ASSETS = {"tiny-dungeon.png": "image/png", "tiny-dungeon-LICENSE.txt": "text/plain; charset=utf-8"}


@app.get("/assets/{name}")
def asset(name: str) -> FileResponse:
    if name not in ASSETS:
        raise HTTPException(404, "not found")
    return FileResponse(WEB / "assets" / name, media_type=ASSETS[name],
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/health")
async def health() -> dict[str, Any]:
    gm = app.state.gm
    try:
        info = await asyncio.wait_for(gm.health(), timeout=5)
    except Exception as e:  # noqa: BLE001
        info = {"ok": False, "provider": "unknown", "detail": str(e), "agent": "unknown"}
    gen = app.state.worldgen
    return {
        "ok": bool(info.get("ok")),
        "gm": info,
        "worldgen": (gen.describe() if gen else {
            "available": False, "kind": "static",
            "detail": app.state.worldgen_error or "только готовые сценарии"}),
        "modes": ["multi", "single"],
    }


@app.get("/api/catalog")
def catalog() -> dict[str, Any]:
    data = content.catalog()
    gen = app.state.worldgen
    data["worldgen"] = (gen.describe() if gen else {"available": False, "kind": "static"})
    return data


@app.post("/api/characters")
def create_character(body: NewHero) -> dict:
    try:
        hero = content.build_hero(body.name, body.hero_class, body.level, body.abilities)
    except ValueError as e:
        raise HTTPException(400, str(e))
    hero_id = content.save_custom_hero(hero)
    return {"id": hero_id, "name": body.name, "card": content.hero_card(hero_id)}


@app.get("/api/rules")
def search_rules(query: str = "", k: int = 4) -> list[dict]:
    if not query.strip():
        return [{"id": r.id, "title": r.title, "text": r.text} for r in rules.load_rules().values()]
    return [{"id": r.id, "title": r.title, "text": r.text} for r in rules.index().search(query, max(1, min(k, 20)))]


@app.get("/api/rules/{rule_id}")
def rule(rule_id: str) -> dict:
    r = rules.get(rule_id)
    if not r:
        raise HTTPException(404, "rule not found")
    return {"id": r.id, "title": r.title, "text": r.text}


# ---------- кампании ----------
@app.get("/api/campaigns")
def campaigns() -> list[dict]:
    return app.state.store.list_campaigns()


@app.post("/api/campaigns")
async def create_campaign(body: NewCampaign) -> dict:
    if body.hero not in content.heroes():
        raise HTTPException(400, f"неизвестный герой {body.hero!r}")
    hero = content.heroes()[body.hero]
    if body.brief:
        gen = app.state.worldgen
        if gen is None:
            raise HTTPException(400, "генератор мира не настроен: укажите DC_WORLD_IMPL и ключ в .env")
        try:
            raw = await gen.generate(body.brief, hero_level=hero.level)
            scenario = Scenario.model_validate(raw)
        except Exception as e:
            log.exception("worldgen_failed")
            raise HTTPException(502, f"генератор мира вернул ошибку: {e}")
        world = scenario.model_dump()
        if world["id"] in content.scenarios():
            world["id"] = f"{world['id']}_{uuid.uuid4().hex[:4]}"
        WORLDS.mkdir(parents=True, exist_ok=True)
        (WORLDS / f"{world['id']}.json").write_text(
            json.dumps(world, ensure_ascii=False, indent=2), encoding="utf-8")
        name = body.name.strip() or world["title"]
        cid = app.state.store.create_campaign_from(name, content.hero(body.hero), world, mode=body.mode)
        return {"id": cid, "name": name, "scenario": world["id"], "generated": True}
    scenario_id = body.scenario or next(iter(sorted(content.scenarios())))
    if scenario_id not in content.scenarios():
        raise HTTPException(400, f"неизвестный сценарий {scenario_id!r}")
    world = content.scenarios()[scenario_id]
    name = body.name.strip() or world.title
    cid = app.state.store.create_campaign(name, hero_id=body.hero, scenario_id=scenario_id, mode=body.mode)
    return {"id": cid, "name": name, "scenario": scenario_id, "generated": False}


@app.get("/api/campaigns/{cid}")
def campaign(cid: str) -> dict:
    try:
        st = app.state.store.load(cid)
        name = app.state.store.campaign_name(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    turns = [e["payload"] for e in app.state.store.events(cid, limit=80, kind="turn")]
    world = st["world"]
    scenario_meta = {k: world.get(k) for k in ("id", "title", "subtitle", "intro", "goal", "difficulty_note",
                                               "recommended", "start")}
    return {
        "id": cid, "name": name, "mode": st.get("meta", {}).get("mode", "multi"),
        "state": engine.public_state(st),
        "world": world,
        "scenario": scenario_meta,
        "turns": turns,
        "chronicle": st.get("chronicle", []),
        "journal": app.state.store.journal(cid, limit=200),
    }


@app.delete("/api/campaigns/{cid}")
def delete_campaign(cid: str) -> dict:
    try:
        deleted = app.state.store.delete_campaign(cid)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    if not deleted:
        raise HTTPException(404, "campaign not found")
    app.state.locks.pop(cid, None)
    return {"deleted": True}


@app.get("/api/campaigns/{cid}/journal")
def journal(cid: str, limit: int = 300) -> list[dict]:
    try:
        app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    return app.state.store.journal(cid, limit=max(1, min(limit, 1000)))


def _sse(event: dict[str, Any]) -> str:
    return f"event: {event.get('type', 'message')}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/campaigns/{cid}/turn")
async def turn(cid: str, body: TurnIn, request: Request):
    try:
        app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    gm = app.state.gm
    stream = "text/event-stream" in request.headers.get("accept", "") or request.query_params.get("stream") == "1"
    lock = app.state.locks.setdefault(cid, asyncio.Lock())

    if not stream:
        async with lock:
            try:
                return await gm.turn(cid, body.action, body.mode, confirm=False)
            except Exception as e:
                log.exception("turn_failed")
                raise HTTPException(503, f"мастер недоступен: {e}")

    async def gen():
        q: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def emit(ev: dict) -> None:
            loop.call_soon_threadsafe(q.put_nowait, ev)

        async with lock:
            task = asyncio.create_task(gm.turn(cid, body.action, body.mode, on_event=emit, confirm=False))
            last = time.time()
            try:
                while True:
                    if task.done() and q.empty():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), 0.5)
                    except TimeoutError:
                        if time.time() - last > 10:
                            last = time.time()
                            yield ": ping\n\n"
                        continue
                    last = time.time()
                    yield _sse(ev)
                    if ev.get("type") == "done":
                        break
                try:
                    await task
                except Exception as e:
                    log.exception("turn_stream_failed")
                    yield _sse({"type": "error", "message": f"Ход прерван: {e}"})
            finally:
                if not task.done():
                    task.cancel()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})


@app.post("/api/campaigns/{cid}/turn/{pending_id}/confirm")
def confirm_turn(cid: str, pending_id: str) -> dict:
    try:
        app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    res = app.state.gm.confirm_turn(pending_id)
    if not res.get("ok", True):
        raise HTTPException(404, res.get("message", "подтверждение не найдено"))
    return res


@app.post("/api/campaigns/{cid}/turn/{pending_id}/discard")
def discard_turn(cid: str, pending_id: str) -> dict:
    try:
        app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    return {"discarded": app.state.gm.discard_turn(pending_id)}


# ---------- память (просмотр/правка/удаление) ----------
@app.get("/api/campaigns/{cid}/memory")
def memory(cid: str) -> dict:
    try:
        st = app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    return {"facts": list(st.get("chronicle", []))}


@app.put("/api/campaigns/{cid}/memory/{index}")
def memory_edit(cid: str, index: int, body: FactIn) -> dict:
    try:
        st = app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    facts = st.setdefault("chronicle", [])
    if not (0 <= index < len(facts)):
        raise HTTPException(404, "факт не найден")
    facts[index] = body.fact
    app.state.store.save(cid, st)
    return {"facts": list(facts)}


@app.delete("/api/campaigns/{cid}/memory/{index}")
def memory_delete(cid: str, index: int) -> dict:
    try:
        st = app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    facts = st.setdefault("chronicle", [])
    if not (0 <= index < len(facts)):
        raise HTTPException(404, "факт не найден")
    facts.pop(index)
    app.state.store.save(cid, st)
    return {"facts": list(facts)}


# ---------- профиль пользователя ----------
@app.get("/api/profile")
def get_profile() -> dict:
    return profile_mod.load_profile()


class FaultsIn(BaseModel):
    tools: list[str] = Field(default_factory=list, max_length=20)


@app.post("/api/debug/faults")
def set_faults(body: FaultsIn) -> dict:
    """Демо обработки ошибок: выбранные инструменты MCP начинают отказывать. Только при DC_DEBUG_FAULTS=1."""
    from . import tools_client

    if not settings.debug_faults:
        raise HTTPException(403, "имитация отказов выключена (DC_DEBUG_FAULTS)")
    tools_client.FAULTS.clear()
    tools_client.FAULTS.update(t for t in body.tools if t in app.state.tools_ctx.tools)
    log.warning("fault_injection tools=%s", sorted(tools_client.FAULTS))
    return {"faults": sorted(tools_client.FAULTS)}


class NoteIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=400)


@app.post("/api/profile/proposals")
def propose_note(body: NoteIn) -> dict:
    """Агент/игрок предлагает запомнить сведение — в профиль оно попадёт только после confirm."""
    res = profile_mod.propose_note(body.text)
    log.info("memory_proposal ok=%s", res["ok"])
    return res


@app.post("/api/profile/proposals/{pid}/confirm")
def confirm_note(pid: str) -> dict:
    res = profile_mod.confirm_proposal(pid)
    if not res["ok"]:
        raise HTTPException(404, res["message"])
    log.info("memory_write confirmed=1")
    return res


@app.post("/api/profile/proposals/{pid}/discard")
def discard_note(pid: str) -> dict:
    log.info("memory_write confirmed=0")
    return profile_mod.discard_proposal(pid)


@app.put("/api/profile")
def put_profile(body: ProfileIn) -> dict:
    return profile_mod.save_profile({"name": body.name, "notes": body.notes})


@app.post("/api/worlds/preview")
async def preview_world(body: WorldBrief) -> dict:
    gen = app.state.worldgen
    if gen is None:
        raise HTTPException(400, "генератор мира не настроен")
    if body.hero not in content.heroes():
        raise HTTPException(400, f"неизвестный герой {body.hero!r}")
    hero = content.heroes()[body.hero]
    try:
        raw = await gen.generate(body.brief, hero_level=hero.level)
        scenario = Scenario.model_validate(raw)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"генератор мира вернул ошибку: {e}")
    return {"world": scenario.model_dump(),
            "difficulty": content.difficulty_for(scenario, hero.level)}


# ---------- интерфейс игрока (агент-Оформитель) ----------
def _ui_layout(cid: str) -> dict:
    ev = app.state.store.events(cid, limit=1, kind="ui_layout")
    return sanitize_layout(ev[-1]["payload"]["layout"]) if ev else default_layout()


def _ui_require(cid: str) -> dict:
    try:
        return app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")


@app.get("/api/campaigns/{cid}/ui")
def get_ui(cid: str) -> dict:
    _ui_require(cid)
    ev = app.state.store.events(cid, limit=1, kind="ui_layout")
    return {"layout": _ui_layout(cid), "customized": bool(ev)}


@app.post("/api/campaigns/{cid}/ui")
async def design_ui(cid: str, body: UIRequest) -> dict:
    st = engine.public_state(_ui_require(cid))
    res = await app.state.ui.design(body.description, _ui_layout(cid), st)
    if res["ok"]:
        app.state.store.add_event(cid, "ui_layout", {"description": body.description, "layout": res["layout"],
                                                     "llm": res["llm"]})
    res["customized"] = res["ok"]
    return res


@app.delete("/api/campaigns/{cid}/ui")
def reset_ui(cid: str) -> dict:
    _ui_require(cid)
    layout = default_layout()
    app.state.store.add_event(cid, "ui_layout", {"description": "сброс", "layout": layout, "llm": None})
    return {"layout": layout, "customized": False}

# ---------- 2D-комната локации (агент-Художник) ----------
class SceneRequest(BaseModel):
    wish: str = Field("", max_length=500)


@app.get("/api/campaigns/{cid}/scene")
def get_scene(cid: str) -> dict:
    st = _ui_require(cid)
    for ev in reversed(app.state.store.events(cid, limit=100, kind="scene")):
        if ev["payload"].get("location") == st["location"]:
            return {"scene": ev["payload"]["scene"]}
    return {"scene": None}


@app.get("/api/campaigns/{cid}/scenes")
def get_scenes(cid: str) -> dict:
    """Последняя нарисованная сцена каждой локации — для атласа."""
    _ui_require(cid)
    out: dict[str, dict] = {}
    for ev in app.state.store.events(cid, limit=500, kind="scene"):
        out[ev["payload"]["location"]] = ev["payload"]["scene"]
    return {"scenes": out}


@app.post("/api/campaigns/{cid}/scene")
async def draw_scene(cid: str, body: SceneRequest) -> dict:
    st = _ui_require(cid)
    titles = {k: v.get("title", k) for k, v in st["world"]["locations"].items()}
    res = await app.state.artist.draw(engine.public_state(st), titles, body.wish)
    app.state.store.add_event(cid, "scene", {"location": st["location"], "wish": body.wish, "scene": res["scene"],
                                             "tool_calls": res["tool_calls"], "llm": res["llm"]})
    return res
