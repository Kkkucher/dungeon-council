# Модуль (мир-данные) — схема и валидация

Модуль — это самодостаточный мир кампании в одном JSON-файле `data/modules/<module_id>.json`.
Мир = данные: мастер ведёт ЛЮБОЙ модуль, а не одну таверну. Движок читает модуль как источник истины
и не изменяет его; состояние кампании (`campaigns.state`) хранит копию модуля.

## Топ-уровень

| Ключ | Обязателен | Назначение |
|---|---|---|
| `id` | да | id модуля (совпадает с именем файла без `.json`) |
| `title` | да | название для UI |
| `campaign` | да | мета кампании: старт, вступление, ASCII-карта (легаси) |
| `locations` | да | карта локаций и выходов |
| `npcs` | нет | реестр не-враждебных персонажей |
| `quests` | нет | квесты со стадиями (логика — этап 2) |
| `scenes` | нет | сцены-заготовки (рендер — этап 4) |

### `campaign`
```json
{ "start_location": "hall", "intro": "текст вступления", "map_ascii": ["..."] }
```
`map_ascii` — временная ASCII-проекция для UI v1; в этапе 4 её заменит `WorldSpec → WorldRender`.

### `locations` (локация)
```json
{
  "title": "Общий зал",
  "description": "…",
  "exits": ["kitchen", "cellar"],
  "enemies": [{ "id": "rat1", "name": "…", "ac": 12, "hp": 7, "hp_max": 7,
                "attack_bonus": 4, "damage": "1d4+2", "hostile": true, "conditions": [] }],
  "loot": { "серебряный ключ": 1 },
  "locked_by": "серебряный ключ"   // опционально: замок, открывается предметом из инвентаря
}
```

### `npcs`
```json
{ "innkeeper": { "name": "Трактирщик Марло", "location": "hall", "description": "…", "role": "информатор" } }
```

### `quests`
```json
{ "find_sister": {
    "title": "Пропавшая сестра", "giver": "innkeeper", "description": "…",
    "stages": [
      { "id": "letter", "objective": "Найти письмо…",
        "trigger": {"type": "has_item", "item": "письмо контрабандистов"},
        "reward": "зелье лечения", "set_flag": "letter_found" }
    ]
} }
```

Стадия продвигается движком по `trigger` (триггеру), **не** Арбитром и не игроком:

| Тип триггера | Условие | Поля |
|---|---|---|
| `has_item` | предмет есть в инвентаре | `item` |
| `at_location` | персонаж в локации | `location` |
| `has_flag` | флаг квеста установлен | `flag` |

- `reward` — предмет, детерминированно выдаваемый в инвентарь при завершении стадии (необязательно).
- `set_flag` — флаг, устанавливаемый при завершении стадии (для цепочек, необязательно).
- Стадия без `trigger` завершается сразу (автопереход).

Состояние квестов живёт в `campaigns.state.quests`: `{ "<qid>": { "stage_index": 0, "flags": {} } }`.
`engine.advance_quests()` вызывается движком после каждой успешной мутации состояния
(`mcp_server._mutate`); `engine.active_objectives()` отдаёт цели для шага «что дальше».

### `scenes`
```json
{ "arrival": { "location": "hall", "description": "…", "npc_ids": ["innkeeper"] } }
```

## Валидатор достижимости (`src/dc/module.py`)

`validate_module(module) -> list[str]` возвращает список ошибок (пустой = валиден). Проверяет:

1. Обязательные ключи `id/title/campaign/locations`.
2. `campaign.start_location` задан и существует в `locations`.
3. Каждый `exits` ссылается только на существующие локации.
4. **Достижимость**: все локации достижимы из стартовой по выходам (BFS/DFS) — нет тупиков-сирот.
5. Ссылки: `npcs[].location` → локация; `quests[].giver` → npc; `quests[].stages[].objective` непуст;
   `scenes[].location` → локация, `scenes[].npc_ids` → существующие npc.

`Store.create_campaign(name, character_file, module_id)` загружает модуль, валидирует его и бросает
`ValueError` при ошибках (в API — HTTP 400), `FileNotFoundError` при отсутствии модуля (HTTP 404).

## API

- `GET /api/modules` → `[{ "id", "title" }]` — список модулей для выбора в UI.
- `POST /api/campaigns` → тело `{ name, character, module_id }`; `module_id` выбирает мир.
