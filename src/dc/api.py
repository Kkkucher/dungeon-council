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
from .llm_factory import create_chat
from .module import list_modules
from .orchestrator import Orchestrator
from .store import Store
from .tools_client import EngineTools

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
    app.state.llm = create_chat()
    async with EngineTools() as tools:
        app.state.orch = Orchestrator(app.state.store, tools, app.state.llm)
        yield
    await app.state.llm.aclose()


app = FastAPI(title="Dungeon Council", lifespan=lifespan)


class NewCampaign(BaseModel):
    name: str = Field("Пьяный гусь", max_length=80)
    character: Literal["bram", "lira"] = "bram"
    module_id: str = "drunken_goose"


class TurnIn(BaseModel):
    action: str = Field(..., min_length=1, max_length=2000)
    mode: Literal["multi", "single"] = "multi"


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/api/health")
async def health() -> dict:
    if settings.provider != "ollama":
        # Облачный провайдер: endpoint и ключ проверяем конфигом, без сетевого запроса.
        ready = bool(settings.llm_base_url)
        return {"ok": ready, "provider": settings.provider, "ollama": False,
                "narrator": ready, "arbiter": ready,
                "models": [settings.narrator_model, settings.arbiter_model],
                "base_url": settings.llm_base_url, "api_key": bool(settings.llm_api_key)}
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            tags = (await c.get(f"{settings.ollama_url}/api/tags")).json()
        names = {m["name"] for m in tags.get("models", [])}
        return {"ok": True, "ollama": True, "narrator": settings.narrator_model in names,
                "arbiter": settings.arbiter_model in names, "models": [settings.narrator_model,
                                                                        settings.arbiter_model]}
    except httpx.HTTPError:
        return {"ok": False, "ollama": False}


@app.get("/api/modules")
def modules() -> list[dict]:
    return list_modules()


@app.get("/api/campaigns")
def campaigns() -> list[dict]:
    return app.state.store.list_campaigns()


@app.post("/api/campaigns")
def create_campaign(body: NewCampaign) -> dict:
    try:
        cid = app.state.store.create_campaign(body.name, CHARACTERS[body.character], body.module_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": cid}


@app.get("/api/campaigns/{cid}")
def campaign(cid: str) -> dict:
    try:
        st = app.state.store.load(cid)
    except KeyError:
        raise HTTPException(404, "campaign not found")
    turns = [e["payload"] for e in app.state.store.events(cid, limit=30, kind="turn")]
    return {"id": cid, "state": engine.public_state(st), "map": st["module"]["campaign"]["map_ascii"],
            "background": st["character"]["background"], "objectives": engine.active_objectives(st),
            "turns": turns}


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
