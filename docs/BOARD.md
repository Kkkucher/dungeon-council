# Доска (Kanban) — до прототипа 7–8 декабря

Колонки: **Backlog → Ready (по DoR, SDD §20) → In progress (≤2 на человека) → Review → Done (по DoD, SDD §19)**.
Владельцев распределите на созвоне; одна задача ≤ 0,5 дня.

## Done (каркас, 06.12)
- [x] SDD (все разделы ТЗ), AGENTS.md со scope/non-goals
- [x] Движок правил + 12 unit-тестов
- [x] MCP-сервер (15 инструментов), MCP-клиент со скрытием campaign_id
- [x] Арбитр + Рассказчик + одноагентный бейзлайн, оркестратор
- [x] REST API + веб-демо (лист персонажа, карта, панель обоснования)
- [x] Eval-харнесс: 23 сценария, метрики single против multi
- [x] Локальные модели: Qwen3.5-9B abliterated (демо), Qwen3.8-27B abliterated (качество)
- [x] Макет UI в Figma

## Ready — 07.12
- [ ] Полный прогон `make eval` и таблица в `docs/EVAL.md` (Evaluation)
- [ ] Тюнинг промпта Арбитра по провалам eval (Agent Design)
- [ ] 10-ходовый прогон основного флоу руками, баги → в Ready (Acceptance)
- [ ] Демо-скрипт на 5 минут `docs/DEMO.md` (защита)
- [ ] 3–5 сценариев eval от каждого участника (Evaluation)

## Backlog — после прототипа
- [ ] Летопись кампании: сжатие памяти каждые 10 ходов (FR-10)
- [ ] LLM-судья: противоречит ли проза фактам (Evaluation)
- [ ] Red teaming: promptfoo/garak, отчёт (Security)
- [ ] UI на Vite/React по макету Figma
- [ ] Эмбеддинги bge-m3 для правил при расширении SRD
- [ ] Langfuse/OTel трейсинг (Observability)
- [ ] Загрузка своего персонажа из JSON (FR-13)
- [ ] Деплой веба на сервер ws, LLM — на Mac через Tailscale
