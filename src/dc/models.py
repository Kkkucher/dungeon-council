"""Pydantic-схемы данных кампании: герой, сценарий (мир), монстр, предмет, заклинание.

Схемы — контракт между контентом (data/*.json), движком и будущими агентами Егора/Дамира.
Дамир возвращает `Scenario` для сгенерированного мира; Егор читает `PublicState`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
DICE_RE = r"^\s*\d*d\d+\s*([+-]\s*\d+)?\s*$"


class Weapon(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    damage: str
    type: str
    ability: Literal["str", "dex", "finesse"] = "str"
    item: str | None = None
    ranged: bool = False
    thrown: bool = False
    notes: str | None = None

    @field_validator("damage")
    @classmethod
    def _dice(cls, v: str) -> str:
        import re

        if not re.match(DICE_RE, v):
            raise ValueError(f"урон должен быть костью вида 1d8 или 2d6+1, получено {v!r}")
        return v


class HP(BaseModel):
    current: int
    max: int

    @model_validator(mode="after")
    def _bounds(self) -> HP:
        if self.max <= 0:
            raise ValueError("hp.max должен быть > 0")
        if not 0 <= self.current <= self.max:
            raise ValueError(f"hp.current={self.current} вне 0..{self.max}")
        return self


class SpellBook(BaseModel):
    known: list[str] = Field(default_factory=list)
    slots: dict[str, int] = Field(default_factory=dict)
    slots_max: dict[str, int] = Field(default_factory=dict)
    ability: str | None = None


class Hero(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    class_: Literal["fighter", "wizard", "rogue", "cleric"] = Field(alias="class")
    level: int = Field(ge=1, le=5)
    background: str = ""
    goal: str = ""
    difficulties: list[str] = Field(default_factory=list)  # заметки для карточки выбора
    portrait: str = "sigil"
    order: int = 100
    abilities: dict[str, int]
    ac: int = Field(ge=5, le=30)
    hp: HP
    speed: int = 30
    skills: list[str] = Field(default_factory=list)
    weapons: dict[str, Weapon]
    spells: SpellBook = Field(default_factory=SpellBook)
    features: dict[str, int] = Field(default_factory=dict)
    features_max: dict[str, int] = Field(default_factory=dict)
    passives: list[str] = Field(default_factory=list)
    inventory: dict[str, int] = Field(default_factory=dict)
    gold: int = 0
    conditions: list[str] = Field(default_factory=list)
    xp: int = 0

    @field_validator("abilities")
    @classmethod
    def _abilities(cls, v: dict[str, int]) -> dict[str, int]:
        missing = [a for a in ABILITIES if a not in v]
        if missing:
            raise ValueError(f"нет характеристик: {missing}")
        for a, score in v.items():
            if not 1 <= score <= 30:
                raise ValueError(f"{a}={score} вне 1..30")
        return v

    @model_validator(mode="after")
    def _consistency(self) -> Hero:
        for name, w in self.weapons.items():
            if not w.item:
                continue
            if w.item not in self.inventory:
                raise ValueError(f"оружие «{name}» ссылается на предмет «{w.item}», которого нет в инвентаре")
        for name in self.features:
            if name not in self.features_max:
                raise ValueError(f"умение «{name}» не описано в features_max")
        return self


class Enemy(BaseModel):
    """Статблок врага. `xp` — по CR, для баланса и прогресса."""

    id: str
    name: str
    kind: str = ""
    ac: int = Field(ge=5, le=30)
    hp: int = 1
    hp_max: int = 1
    attack_bonus: int = 0
    damage: str = "1d4"
    hostile: bool = True
    attacks: int = Field(1, ge=1, le=4)
    conditions: list[str] = Field(default_factory=list)
    xp: int = Field(0, ge=0)
    save_bonus: int = 0
    vulnerabilities: list[str] = Field(default_factory=list)  # типы урона
    tags: list[str] = Field(default_factory=list)  # undead, beast, humanoid
    pack_tactics: bool = False
    loot: dict[str, int] = Field(default_factory=dict)
    notes: str = ""

    @model_validator(mode="after")
    def _bounds(self) -> Enemy:
        if self.hp_max <= 0:
            raise ValueError("hp_max должен быть > 0")
        if not 0 <= self.hp <= self.hp_max:
            raise ValueError(f"hp={self.hp} вне 0..{self.hp_max}")
        return self


class Location(BaseModel):
    title: str
    kind: str = "room"  # room | hall | crypt | cave | dock | outdoor | corridor | closet | chamber
    description: str = ""
    exits: list[str] = Field(default_factory=list)
    enemies: list[Enemy] = Field(default_factory=list)
    loot: dict[str, int] = Field(default_factory=dict)
    locked_by: str | None = None
    ambient: str | None = None


class Npc(BaseModel):
    """Не-враждебный персонаж (реестр сценария)."""

    id: str
    name: str
    location: str
    description: str = ""
    role: str = ""


class QuestStage(BaseModel):
    """Стадия квеста. Триггер — условие завершения, которое проверяет движок (не Арбитр)."""

    id: str
    objective: str
    trigger: dict[str, str] | None = None  # {"type": "has_item"|"at_location"|"has_flag", ...}
    reward: str | None = None
    set_flag: str | None = None


class Quest(BaseModel):
    """Квест сценария: стадии продвигает движок по триггерам, награду выдаёт тоже движок."""

    id: str
    title: str
    description: str = ""
    giver: str | None = None  # id npc
    stages: list[QuestStage] = Field(default_factory=list)


class Scenario(BaseModel):
    """Сценарий = мир кампании. Дамир генерирует ровно эту структуру."""

    id: str
    title: str
    subtitle: str = ""
    intro: str = ""
    goal: str = ""
    start: str
    recommended: list[str] = Field(default_factory=list)  # id героев
    order: int = 100
    difficulty_note: str = ""
    locations: dict[str, Location]
    layout: dict[str, dict[str, float]] = Field(default_factory=dict)  # id -> {x, y} для графа
    map_ascii: list[str] = Field(default_factory=list)
    npcs: dict[str, Npc] = Field(default_factory=dict)
    quests: dict[str, Quest] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _world_consistency(self) -> Scenario:
        if self.start not in self.locations:
            raise ValueError(f"start={self.start!r} отсутствует в locations")
        for lid, loc in self.locations.items():
            for ex in loc.exits:
                if ex not in self.locations:
                    raise ValueError(f"локация {lid}: выход {ex!r} не существует")
            if lid in loc.exits:
                raise ValueError(f"локация {lid} выходит сама в себя")
            for key, enemy in enumerate(loc.enemies):
                if not enemy.id:
                    raise ValueError(f"локация {lid}: у врага #{key} нет id")
        ids = [e.id for loc in self.locations.values() for e in loc.enemies]
        if len(ids) != len(set(ids)):
            raise ValueError("id врагов должны быть уникальны в пределах мира")
        for nid, npc in self.npcs.items():
            if npc.location not in self.locations:
                raise ValueError(f"npc {nid}: локация {npc.location!r} не существует")
        for qid, quest in self.quests.items():
            if quest.giver and quest.giver not in self.npcs:
                raise ValueError(f"квест {qid}: giver {quest.giver!r} не найден")
            for stage in quest.stages:
                if not stage.objective:
                    raise ValueError(f"квест {qid}: стадия без objective")
                trig = stage.trigger
                if trig:
                    t = trig.get("type")
                    if t not in ("has_item", "at_location", "has_flag"):
                        raise ValueError(f"квест {qid}: неизвестный триггер {t!r}")
                    if t == "at_location" and trig.get("location") not in self.locations:
                        raise ValueError(f"квест {qid}: триггер at_location ссылается на {trig.get('location')!r}")
        return self


class Item(BaseModel):
    name: str
    kind: Literal["heal", "flavor", "quest"] = "flavor"
    dice: str | None = None
    description: str = ""
    rule: str = "items.inventory"


class SpellInfo(BaseModel):
    name: str
    level: int = Field(ge=0, le=9)
    kind: Literal["attack", "auto", "sleep", "heal", "save", "area"]
    rule: str
    damage: str | None = None
    type: str | None = None
    heal: str | None = None
    add_mod: bool = False
    bonus_action: bool = False
    darts: int | None = None
    pool: str | None = None
    save_ability: str | None = None
    notes: str = ""


class PublicState(BaseModel):
    """То, что видит UI. Полная форма — engine.public_state()."""

    character: dict
    turn: dict
    location: dict
    visited: list[str] = Field(default_factory=list)
    progress: dict = Field(default_factory=dict)


class TurnResult(BaseModel):
    trace_id: str
    mode: str
    action: str
    narration: str
    verdict: str | None = None
    rationale: str | None = None
    facts: list[str] = Field(default_factory=list)
    rules: list[dict] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)
    llm_calls: list[dict] = Field(default_factory=list)
    state: dict
    latency_s: float = 0.0
    stages: list[dict] = Field(default_factory=list)