"""Заглушка Дамира: генерация 2D-мира по описанию.

Основной путь — облачная модель, которая возвращает JSON в схеме dc.models.Scenario.
Если ключа нет или модель ответила мусором, работает процедурный fallback на готовом шаблоне,
чтобы UI можно было проверить без ключей. Когда Дамир принесёт своего агента, поменяйте DC_WORLD_IMPL.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cloud_llm import CloudChat

from dc import content
from dc.models import Scenario

log = logging.getLogger("dc.kostyl.damir")

SYSTEM = """Ты — генератор 2D-мира для текстовой ролевой игры по SRD 5.1.
Верни СТРОГО один JSON-объект без markdown и пояснений. Схема:
{
  "id": "латиницей_без_пробелов",
  "title": "название на русском",
  "subtitle": "одна строка",
  "intro": "2-3 предложения вступления",
  "goal": "цель кампании",
  "start": "id стартовой локации",
  "recommended": ["bram"],
  "order": 30,
  "difficulty_note": "для кого сложно",
  "locations": {
    "id": {"title": "...", "kind": "room", "description": "...", "exits": ["другой_id"],
            "enemies": [{"id":"goblin1","name":"гоблин","ac":15,"hp":7,"hp_max":7,
                         "attack_bonus":4,"damage":"1d6+2","xp":50,"tags":["humanoid"]}],
            "loot": {"зелье лечения": 1}}
  },
  "layout": {"id": {"x": 80, "y": 80, "w": 240, "h": 160}}
}
Правила: 5-7 локаций, связный граф, стартовая локация без врагов, 2-3 боя. layout задавай прямоугольниками x,y,w,h в системе 0..1200/0..760, комнаты не должны пересекаться.
Для героя 1-2 уровня суммарный XP самого опасного боя не выше 100, для 3-го — не выше 225.
Используй только предметы из списка: зелье лечения, зелье большего лечения, травяной отвар,
серебряный ключ, письмо контрабандистов, ключ от кандалов, медальон сестры, ключ архивариуса, гримуар,
тесак, свеча, целительные травы, верёвка, трут, факел, плащ, воровские инструменты, золотые монеты.
Все exit должны существовать, id врагов уникальны."""


class CloudWorldGenerator:
    def __init__(self) -> None:
        self.chat = CloudChat() if os.getenv("KOSTYL_API_KEY", "").strip() else None

    def describe(self) -> dict[str, Any]:
        if self.chat:
            return {"available": True, "kind": "cloud", "model": self.chat.model,
                    "detail": "генерация через облако, fallback — шаблон"}
        return {"available": True, "kind": "fallback", "model": "template",
                "detail": "нет KOSTYL_API_KEY: генерация идёт по шаблону"}

    async def generate(self, brief: str, *, hero_level: int = 1) -> dict[str, Any]:
        if self.chat:
            try:
                raw = await self.chat.chat(
                    self.chat.model,
                    [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": f"Описание мира: {brief}\nУровень героя: {hero_level}"}],
                    fmt="json", temperature=0.7, retries=1,
                )
                text = raw.get("content") or ""
                data = json.loads(text[text.find("{"):text.rfind("}") + 1])
                Scenario.model_validate(data)  # ранняя проверка
                data["id"] = "gen_" + str(data["id"]).replace(" ", "_")[:32]
                return data
            except Exception as e:  # noqa: BLE001
                log.warning("damir_cloud_failed: %s", e)
        return self._fallback(brief, hero_level)

    def _fallback(self, brief: str, hero_level: int) -> dict[str, Any]:
        base_id = "missing_sister" if hero_level >= 3 else "stolen_grimoire"
        world = content.scenario(base_id)
        world["id"] = "gen_" + base_id
        world["title"] = (brief.strip().split(".")[0][:48] or world["title"]).strip()
        world["subtitle"] = "Сгенерировано по описанию (шаблон без облака)"
        world["intro"] = f"{world['intro']} Мир собран по заявке: {brief[:300]}"
        world["order"] = 30
        return world


# Имя для DC_WORLD_IMPL
WorldGenerator = CloudWorldGenerator