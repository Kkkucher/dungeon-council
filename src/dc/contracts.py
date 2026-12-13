"""Контракты для интеграции с агентами Егора и Дамира.

Ядро (API, движок, UI) знает только эти протоколы. Реализации подключаются через переменные
окружения `DC_GM_IMPL` и `DC_WORLD_IMPL` в формате `module:Class` или `путь/к/файлу.py:Class`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

EventSink = Callable[[dict[str, Any]], None]


@runtime_checkable
class ChatClient(Protocol):
    """LLM-клиент. Егор может подменить его своим (облако, другой рантайм)."""

    async def chat(self, model: str, messages: list[dict[str, Any]], tools: list[dict] | None = None,
                   fmt: str | None = None, temperature: float = 0.3, retries: int = 2) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...

    def describe(self) -> dict[str, Any]: ...

    async def health(self) -> dict[str, Any]: ...


@runtime_checkable
class GameMasterAgent(Protocol):
    """Агент ведения игры. `turn` — единственная точка входа для API."""

    async def turn(self, campaign_id: str, action: str, mode: str = "multi",
                   on_event: EventSink | None = None) -> dict[str, Any]: ...

    def describe(self) -> dict[str, Any]: ...

    async def health(self) -> dict[str, Any]: ...


@runtime_checkable
class WorldGenerator(Protocol):
    """Генератор 2D-мира (Дамир). Возвращает словарь в схеме `dc.models.Scenario`."""

    async def generate(self, brief: str, *, hero_level: int = 1) -> dict[str, Any]: ...

    def describe(self) -> dict[str, Any]: ...