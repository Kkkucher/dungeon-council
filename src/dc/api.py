"""FastAPI: REST для веб-клиента + раздача статики. Запуск: `make run` → http://127.0.0.1:8300"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import engine, rules
from .config import ROOT, settings
from .llm import make_llm
from .orchestrator import Orchestrator
from .scene_agent import SceneArtist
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

CHARACTERS = {"bram": "bram_fighter.json", "lira": "lira_wizard.json"}
WEB = Path(__file__).parent / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = Store()
    app.state.llm = make_llm()
    async with EngineTools() as tools:
        app.state.orch = Orchestrator(app.state.store, tools, app.state.llm)
        app.state.ui = UIDesigner(app.state.llm)
        app.state.artist = SceneArtist(app.state.llm)
        yield
    await app.state.llm.aclose()


app = FastAPI(title="Dungeon Council", lifespan=lifespan)


class NewCampaign(BaseModel):
    name: str = Field("Пьяный гусь", max_length=80)
    character: Literal["bram", "lira"] = "bram"


class TurnIn(BaseModel):
    action: str = Field(..., min_length=1, max_length=2000)
    mode: Literal["multi", "single"] = "multi"


class SceneRequest(BaseModel):
    wish: str = Field("", max_length=500)


class UIRequest(BaseModel):
    description: str = Field(..., min_length=1, max_length=MAX_DESCRIPTION_LEN)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


ASSETS = {"tiny-dungeon.png": "image/png", "tiny-dungeon-LICENSE.txt": "text/plain; charset=utf-8"}


@app.get("/assets/{name}")
def asset(name: str) -> FileResponse:
    if name not in ASSETS:
        raise HTTPException(404, "not found")
    return FileResponse(WEB / "assets" / name, media_type=ASSETS[name],
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/health")
async def health() -> dict:
    cloud = [n for n in app.state.llm.names if n != "ollama"]
    if cloud:
        return {"ok": True, "ollama": "ollama" in app.state.llm.names, "narrator": True, "arbiter": True,
                "providers": app.state.llm.names}
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            tags = (await c.get(f"{settings.ollama_url}/api/tags")).json()
        names = {m["name"] for m in tags.get("models", [])}
        return {"ok": True, "ollama": True, "narrator": settings.narrator_model in names,
                "arbiter": settings.arbiter_model in names, "models": [settings.narrator_model,
                                                                        settings.arbiter_model]}
    except httpx.HTTPError:
        return {"ok": False, "ollama": False}


@app.get("/api/campaigns")
def campaigns() -> list[dict]:
    return app.state.store.list_campaigns()


@app.post("/api/campaigns")
def create_campaign(body: NewCampaign) -> dict:
    cid = app.state.store.create_campaign(body.name, CHARACTERS[body.character], "drunken_goose.json")
    return {"id": cid}


@app.get("/api/campaigns/{cid}")
def campaign(cid: str) -> dict:
    try:
        st = app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    turns = [e["payload"] for e in app.state.store.events(cid, limit=30, kind="turn")]
    return {"id": cid, "state": engine.public_state(st), "map": st["world"]["map_ascii"],
            "background": st["character"]["background"], "turns": turns}


@app.post("/api/campaigns/{cid}/turn")
async def turn(cid: str, body: TurnIn) -> dict:
    try:
        app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    return await app.state.orch.turn(cid, body.action, body.mode)


@app.get("/api/rules/{rule_id}")
def rule(rule_id: str) -> dict:
    r = rules.get(rule_id)
    if not r:
        raise HTTPException(404, "rule not found")
    return {"id": r.id, "title": r.title, "text": r.text}


# ---------- интерфейс игрока (агент-Оформитель) ----------
def _layout(cid: str) -> dict:
    ev = app.state.store.events(cid, limit=1, kind="ui_layout")
    return sanitize_layout(ev[-1]["payload"]["layout"]) if ev else default_layout()


def _require(cid: str) -> dict:
    try:
        return app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")


@app.get("/api/campaigns/{cid}/ui")
def get_ui(cid: str) -> dict:
    _require(cid)
    return {"layout": _layout(cid)}


@app.post("/api/campaigns/{cid}/ui")
async def design_ui(cid: str, body: UIRequest) -> dict:
    st = engine.public_state(_require(cid))
    res = await app.state.ui.design(body.description, _layout(cid), st)
    if res["ok"]:
        app.state.store.add_event(cid, "ui_layout", {"description": body.description, "layout": res["layout"],
                                                     "llm": res["llm"]})
    return res


@app.delete("/api/campaigns/{cid}/ui")
def reset_ui(cid: str) -> dict:
    _require(cid)
    layout = default_layout()
    app.state.store.add_event(cid, "ui_layout", {"description": "сброс", "layout": layout, "llm": None})
    return {"layout": layout}


# ---------- 2D-сцена локации (агент-Художник) ----------
@app.get("/api/campaigns/{cid}/scene")
def get_scene(cid: str) -> dict:
    st = _require(cid)
    for ev in reversed(app.state.store.events(cid, limit=50, kind="scene")):
        if ev["payload"]["location"] == st["location"]:
            return {"scene": ev["payload"]["scene"]}
    return {"scene": None}


@app.post("/api/campaigns/{cid}/scene")
async def draw_scene(cid: str, body: SceneRequest) -> dict:
    st = _require(cid)
    titles = {k: v["title"] for k, v in st["world"]["locations"].items()}
    res = await app.state.artist.draw(engine.public_state(st), titles, body.wish)
    app.state.store.add_event(cid, "scene", {"location": st["location"], "wish": body.wish, "scene": res["scene"],
                                             "tool_calls": res["tool_calls"], "llm": res["llm"]})
    return res
