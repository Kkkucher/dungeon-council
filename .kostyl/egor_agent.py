"""Заглушка Егора: выбор реализации агента.

Вставьте KOSTYL_API_KEY + KOSTYL_MODEL в .env — и приложение само переключится на облако.
Без ключа: KOSTYL_OLLAMA=1 — тот же оркестратор на локальной Ollama, иначе офлайн-демо.

Ядро (FastAPI) не знает, что здесь внутри: оно вызывает только GameMasterAgent.turn().
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cloud_llm import CloudChat
from game_master import Orchestrator
from offline_demo import DemoGameMaster


class GameMaster:
    def __init__(self, store, tools):
        self.llm = None
        if os.getenv("KOSTYL_API_KEY", "").strip():
            self.impl = Orchestrator(store, tools, CloudChat())
            self.llm = self.impl.llm
        elif os.getenv("KOSTYL_OLLAMA", "").strip().lower() in ("1", "true", "yes"):
            # Без облачного ключа — локальная Ollama (DC_OLLAMA_URL, DC_*_MODEL) тем же оркестратором.
            from dc.llm import OllamaChat

            self.impl = Orchestrator(store, tools, OllamaChat())
            self.llm = self.impl.llm
        else:
            self.impl = DemoGameMaster(store, tools)

    def describe(self) -> dict:
        return self.impl.describe()

    async def health(self) -> dict:
        return await self.impl.health()

    async def turn(self, campaign_id: str, action: str, mode: str = "multi", on_event=None,
                   confirm: bool = True) -> dict:
        if hasattr(self.impl, "confirm_turn"):
            return await self.impl.turn(campaign_id, action, mode, on_event, confirm=confirm)
        return await self.impl.turn(campaign_id, action, mode, on_event)

    def confirm_turn(self, pending_id: str, on_event=None) -> dict:
        fn = getattr(self.impl, "confirm_turn", None)
        return fn(pending_id, on_event) if fn else {"ok": False, "message": "офлайн-демо: подтверждений нет"}

    def discard_turn(self, pending_id: str) -> bool:
        fn = getattr(self.impl, "discard_turn", None)
        return fn(pending_id) if fn else False

    async def aclose(self) -> None:
        closer = getattr(self.impl, "aclose", None)
        if closer:
            await closer()
        elif self.llm is not None:
            await self.llm.aclose()


# Совместимость с прежним именем в документации
CloudGameMaster = GameMaster