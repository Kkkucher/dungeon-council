"""Настройки из переменных окружения (и .env, если есть). Секретов нет."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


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
    num_ctx: int = int(os.getenv("DC_NUM_CTX", "8192"))
    db_path: Path = ROOT / os.getenv("DC_DB_PATH", "var/dc.sqlite3")
    seed: str = os.getenv("DC_SEED", "")
    max_tool_rounds: int = int(os.getenv("DC_MAX_TOOL_ROUNDS", "6"))
    # Порядок провайдеров LLM: "ollama" (по умолчанию) или, например, "gemini,groq,ollama"
    llm_chain: str = os.getenv("DC_LLM_CHAIN", "ollama")
    llm_timeout: float = float(os.getenv("DC_LLM_TIMEOUT", "300"))


settings = Settings()
