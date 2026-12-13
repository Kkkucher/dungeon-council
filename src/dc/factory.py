"""Фабрика реализаций: Ollama/облако, оркестратор/агент Егора, статический мир/генератор Дамира."""

from __future__ import annotations

import importlib
import importlib.util
import sys
import uuid
from pathlib import Path
from typing import Any

from .config import ROOT, settings
from .contracts import ChatClient, GameMasterAgent, WorldGenerator
from .llm import OllamaChat
from .store import Store
from .tools_client import EngineTools


def load_object(spec: str) -> Any:
    """Загрузить класс по `module:Class` или `путь/файл.py:Class`.

    Путь поддерживает .kostyl: временные реализации лежат вне пакета и не попадают в ядро.
    """
    if ":" not in spec:
        raise ValueError(f"ожидался формат module:Class, получено {spec!r}")
    target, attr = spec.rsplit(":", 1)
    if target.endswith(".py") or "/" in target or "\\" in target:
        path = Path(target)
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise FileNotFoundError(f"файл реализации не найден: {path}")
        name = f"dc_plugin_{uuid.uuid4().hex[:8]}"
        module_spec = importlib.util.spec_from_file_location(name, path)
        if module_spec is None or module_spec.loader is None:
            raise ImportError(f"не удалось загрузить {path}")
        module = importlib.util.module_from_spec(module_spec)
        sys.path.insert(0, str(path.parent))
        try:
            module_spec.loader.exec_module(module)
        finally:
            sys.path.pop(0)
    else:
        module = importlib.import_module(target)
    obj = getattr(module, attr, None)
    if obj is None:
        raise AttributeError(f"в {spec!r} нет атрибута {attr!r}")
    return obj


def build_chat() -> ChatClient:
    spec = settings.chat_impl
    if spec in ("", "core", "ollama", "default"):
        return OllamaChat()
    obj = load_object(spec)
    return obj() if isinstance(obj, type) else obj


def build_gm(store: Store, tools: EngineTools) -> GameMasterAgent:
    """Тонкая прослойка: реализация агента приходит из .kostyl или от Егора."""
    spec = settings.gm_impl
    if spec in ("", "core", "default"):
        raise RuntimeError("DC_GM_IMPL не задан: укажите module:Class или .kostyl/egor_agent.py:GameMaster")
    obj = load_object(spec)
    if not isinstance(obj, type):
        return obj
    try:
        return obj(store, tools)
    except TypeError:
        return obj(store=store, tools=tools)


def build_worldgen() -> WorldGenerator | None:
    spec = settings.world_impl
    if spec in ("", "static", "none", "off"):
        return None
    obj = load_object(spec)
    return obj() if isinstance(obj, type) else obj