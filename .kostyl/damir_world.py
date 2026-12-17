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

SYSTEM = """Ты — генератор приключения для текстовой ролевой игры по SRD 5.1.
Придумай цельный сюжет: завязку (intro/goal), цепочку задач (quests) и логический финал —
последняя стадия квеста должна закрывать цель кампании. Верни СТРОГО один JSON-объект без markdown и пояснений.

Схема:
{
  "id": "латиницей_без_пробелов",
  "title": "название на русском",
  "subtitle": "одна строка",
  "intro": "2-3 предложения завязки: кто нанял героя и что случилось",
  "goal": "итоговая цель кампании",
  "start": "id стартовой локации",
  "recommended": ["bram"],
  "order": 30,
  "difficulty_note": "для кого сложно",
  "locations": {
    "id": {"title": "...", "kind": "room", "description": "...", "exits": ["другой_id"],
            "locked_by": "предмет-ключ или null",
            "enemies": [{"id":"goblin1","name":"гоблин","ac":15,"hp":7,"hp_max":7,
                         "attack_bonus":4,"damage":"1d6+2","xp":50,"tags":["humanoid"],
                         "loot": {"золотые монеты": 5}}],
            "loot": {"зелье лечения": 1}}
  },
  "npcs": {
    "id": {"id": "...", "name": "...", "location": "id локации", "description": "...",
           "role": "наниматель|союзник|злодей|информатор"}
  },
  "quests": {
    "id": {
      "id": "...", "title": "...", "description": "1 предложение о завязке",
      "giver": "id npc из npcs (или null)",
      "stages": [
        {"id": "s1", "objective": "завязка: что узнать/найти",
         "trigger": {"type": "has_item", "item": "название предмета из чьего-то loot"}},
        {"id": "s2", "objective": "развитие сюжета",
         "trigger": {"type": "at_location", "location": "id локации"}},
        {"id": "sN", "objective": "финал: освободить/победить/вернуть",
         "trigger": {"type": "has_item", "item": "предмет-цель"}}
      ]
    }
  },
  "layout": {"id": {"x": 80, "y": 80, "w": 240, "h": 160}}
}

Правила:
1. 5-7 локаций, связный граф; стартовая локация без врагов; 2-3 боя.
2. Сюжет = 1 квест из 2-4 стадий: завязка → развитие → логический финал, закрывающий goal.
3. Триггеры стадий:
   - has_item: предмет ОБЯЗАН лежать в "loot" какой-то достижимой локации или врага;
   - at_location: локация обязана существовать;
   - has_flag: флаг обязан ставиться (set_flag) более ранней стадией.
4. Запертые локации (locked_by): ключ обязан лежать в loot достижимой ДО замка локации.
   Не запирай стартовую локацию и не клади ключ за ту дверь, которую он открывает.
5. layout задавай прямоугольниками x,y,w,h в системе 0..1200/0..760, комнаты не пересекаются.
6. Для героя 1-2 уровня суммарный XP самого опасного боя не выше 100, для 3-го — не выше 225.
7. Используй ТОЛЬКО предметы из списка: зелье лечения, зелье большего лечения, травяной отвар,
   серебряный ключ, ключ от кандалов, ключ архивариуса, письмо контрабандистов, медальон сестры,
   гримуар, тесак, свеча, целительные травы, верёвка, трут, факел, плащ, воровские инструменты,
   золотые монеты. Сюжетные предметы бери из этого же списка.
8. Все exit должны существовать, id врагов и npc уникальны, giver ссылается на существующий npc."""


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
            feedback = ""
            for attempt in range(3):
                user = f"Описание мира: {brief}\nУровень героя: {hero_level}"
                if feedback:
                    user += (f"\n\nТвой предыдущий мир не прошёл проверку проходимости:\n{feedback}\n"
                             "Исправь эти проблемы и верни новый JSON.")
                try:
                    raw = await self.chat.chat(
                        self.chat.model,
                        [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": user}],
                        fmt="json", temperature=0.7, retries=1,
                    )
                    text = raw.get("content") or ""
                    data = json.loads(text[text.find("{"):text.rfind("}") + 1])
                    scenario = Scenario.model_validate(data)  # структурная проверка
                    problems = content.scenario_walkability(scenario)
                    if problems:
                        feedback = "; ".join(problems[:8])
                        log.warning("damir_unwalkable attempt=%d: %s", attempt, feedback)
                        continue
                    data["id"] = "gen_" + str(data["id"]).replace(" ", "_")[:32]
                    return data
                except Exception as e:  # noqa: BLE001
                    feedback = str(e)[:300]
                    log.warning("damir_cloud_failed attempt=%d: %s", attempt, e)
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