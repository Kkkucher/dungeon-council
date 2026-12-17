"""Настройки из переменных окружения (и .env, если есть). Секретов в проекте нет."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
VAR = ROOT / "var"


def _load_dotenv() -> None:
    env = ROOT / ".env"
    try:
        text = env.read_text(encoding="utf-8")
    except OSError:  # нет файла или нет доступа (песочница) — работаем на дефолтах
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

DEFAULT_MODEL = "huihui_ai/qwen3.5-abliterated:9b"


@dataclass(frozen=True)
class Settings:
    ollama_url: str = os.getenv("DC_OLLAMA_URL", "http://127.0.0.1:11434")
    narrator_model: str = os.getenv("DC_NARRATOR_MODEL", DEFAULT_MODEL)
    arbiter_model: str = os.getenv("DC_ARBITER_MODEL", DEFAULT_MODEL)
    ui_model: str = os.getenv("DC_UI_MODEL", DEFAULT_MODEL)
    scene_model: str = os.getenv("DC_SCENE_MODEL", DEFAULT_MODEL)
    # Отдельный клиент LLM для Художника (module:Class или .kostyl/файл.py:Class); пусто — как у мастера
    scene_chat_impl: str = os.getenv("DC_SCENE_CHAT_IMPL", "")
    # Эмбеддер для RAG по спрайтам: "" — BM25 без векторов, "ollama" — локальный DC_EMBED_MODEL,
    # иначе module:Class / .kostyl/файл.py:Class (например, облачный)
    embed_impl: str = os.getenv("DC_EMBED_IMPL", "")
    embed_model: str = os.getenv("DC_EMBED_MODEL", "bge-m3")
    num_ctx: int = int(os.getenv("DC_NUM_CTX", "8192"))
    db_path: Path = ROOT / os.getenv("DC_DB_PATH", "var/dc.sqlite3")
    seed: str = os.getenv("DC_SEED", "")
    max_tool_rounds: int = int(os.getenv("DC_MAX_TOOL_ROUNDS", "6"))
    tool_timeout: float = float(os.getenv("DC_TOOL_TIMEOUT", "20"))
    fault_tools: str = os.getenv("DC_FAULT_TOOLS", "")
    debug_faults: bool = os.getenv("DC_DEBUG_FAULTS", "").lower() in ("1", "true", "yes")
    llm_timeout: float = float(os.getenv("DC_LLM_TIMEOUT", "300"))
    # Швы интеграции с командой: module:Class или путь к .py:Class.
    gm_impl: str = os.getenv("DC_GM_IMPL", ".kostyl/egor_agent.py:GameMaster")
    world_impl: str = os.getenv("DC_WORLD_IMPL", "static")
    chat_impl: str = os.getenv("DC_CHAT_IMPL", "core")
    # MCP-клиент в том же процессе (быстрее, нужно для тестов и офлайн-демо).
    mcp_inmemory: bool = os.getenv("DC_MCP_INMEMORY", "").lower() in ("1", "true", "yes")
    # Разрешить генерацию мира через DC_WORLD_IMPL (иначе только готовые сценарии).
    worldgen: bool = os.getenv("DC_WORLDGEN", "auto").lower() not in ("0", "false", "no")
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        x.strip() for x in os.getenv("DC_CORS", "").split(",") if x.strip()
    ))


settings = Settings()