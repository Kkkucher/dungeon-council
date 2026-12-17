"""MCP-клиент к движку: держит сессию, отдаёт схемы инструментов в формате Ollama, подставляет campaign_id."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from contextlib import AsyncExitStack
from typing import Any, Self

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import settings

HIDDEN_PARAMS = {"campaign_id"}
log = logging.getLogger("dc.tools")
# Инструменты, которые сейчас «ломаются» (DC_FAULT_TOOLS или /api/debug/faults при DC_DEBUG_FAULTS=1)
FAULTS: set[str] = {t.strip() for t in settings.fault_tools.split(",") if t.strip()}


class EngineTools:
    def __init__(self, in_memory: bool = False):
        self.in_memory = in_memory
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.tools: dict[str, dict[str, Any]] = {}

    async def __aenter__(self) -> Self:
        if self.in_memory:
            from mcp.shared.memory import create_connected_server_and_client_session

            from .mcp_server import mcp

            self.session = await self._stack.enter_async_context(
                create_connected_server_and_client_session(mcp._mcp_server)
            )
        else:
            params = StdioServerParameters(command=sys.executable, args=["-m", "dc.mcp_server"],
                                           env=dict(os.environ))
            read, write = await self._stack.enter_async_context(stdio_client(params))
            self.session = await self._stack.enter_async_context(ClientSession(read, write))
            await self.session.initialize()
        listed = await self.session.list_tools()
        for t in listed.tools:
            schema = json.loads(json.dumps(t.inputSchema))
            for p in HIDDEN_PARAMS:
                schema.get("properties", {}).pop(p, None)
                if p in schema.get("required", []):
                    schema["required"].remove(p)
            self.tools[t.name] = {"description": t.description or "", "parameters": schema}
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    def ollama_schema(self, allowed: set[str] | None = None) -> list[dict[str, Any]]:
        return [
            {"type": "function", "function": {"name": n, "description": t["description"], "parameters": t["parameters"]}}
            for n, t in self.tools.items()
            if allowed is None or n in allowed
        ]

    async def call(self, campaign_id: str, name: str, args: dict[str, Any] | None,
                   allowed: set[str] | None = None) -> Any:
        if name not in self.tools or (allowed is not None and name not in allowed):
            return {"ok": False, "message": f"Инструмент «{name}» недоступен этому агенту."}
        props = self.tools[name]["parameters"].get("properties", {})
        clean = {k: v for k, v in (args or {}).items() if k in props}  # лишнее (в т.ч. campaign_id) отбрасываем
        assert self.session is not None
        if name in FAULTS:  # имитация отказа внешнего сервиса для демонстрации обработки ошибок
            log.warning("tool_error name=%s kind=fault_injected", name)
            return {"ok": False, "error": "fault_injected",
                    "message": f"Инструмент «{name}» временно недоступен (имитация отказа сервиса)."}
        try:
            res = await asyncio.wait_for(self.session.call_tool(name, {**clean, "campaign_id": campaign_id}),
                                         timeout=settings.tool_timeout)
        except TimeoutError:
            log.warning("tool_error name=%s kind=timeout after=%ss", name, settings.tool_timeout)
            return {"ok": False, "error": "timeout",
                    "message": f"Инструмент «{name}» не ответил за {settings.tool_timeout} с."}
        except Exception as e:  # noqa: BLE001 — сбой транспорта/сервера MCP не должен ронять ход
            log.warning("tool_error name=%s kind=%s", name, type(e).__name__)
            return {"ok": False, "error": type(e).__name__, "message": f"Ошибка инструмента «{name}»: {type(e).__name__}."}
        if res.isError:
            text = " ".join(getattr(c, "text", "") for c in res.content)
            return {"ok": False, "message": f"Ошибка инструмента: {text[:300]}"}
        sc = res.structuredContent
        if isinstance(sc, dict):
            return sc["result"] if set(sc) == {"result"} else sc
        texts = [getattr(c, "text", "") for c in res.content]
        parsed = []
        for t in texts:
            try:
                parsed.append(json.loads(t))
            except json.JSONDecodeError:
                parsed.append(t)
        return parsed[0] if len(parsed) == 1 else parsed