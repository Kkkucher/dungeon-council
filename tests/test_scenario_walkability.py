"""Сценарии должны быть проходимы: достижимость локаций (с ключами) и добываемость целей."""

from dc import content
from dc.models import Location, Scenario


def _items_in(loc: Location) -> dict[str, int]:
    out = dict(loc.loot)
    for e in loc.enemies:
        for item, qty in e.loot.items():
            out[item] = out.get(item, 0) + qty
    return out


def _problems(sc: Scenario) -> list[str]:
    problems: list[str] = []
    locs = sc.locations
    start = sc.start
    if start not in locs:
        return [f"start {start!r} не существует"]

    # 1) корректность ссылок выходов
    for lid, loc in locs.items():
        for e in loc.exits:
            if e not in locs:
                problems.append(f"{lid}: выход в несуществующую локацию {e!r}")

    # 2) достижимость с ключами (BFS: ключ берётся из добычи уже достижимых комнат)
    reachable = {start}
    keys: set[str] = set()
    changed = True
    while changed:
        changed = False
        for lid in list(reachable):
            keys.update(_items_in(locs[lid]))
        for lid in list(reachable):
            for e in locs[lid].exits:
                if e in reachable:
                    continue
                lock = locs[e].locked_by
                if lock and lock not in keys:
                    continue
                reachable.add(e)
                changed = True

    for lid in locs:
        if lid not in reachable:
            lock = locs[lid].locked_by
            problems.append(f"{lid}: недостижима" + (f" (заперта на {lock!r})" if lock else ""))

    # 3) предметы-цели квестов (has_item) должны где-то добываться
    all_items: set[str] = set()
    for loc in locs.values():
        all_items.update(_items_in(loc))
    for qid, quest in sc.quests.items():
        for stage in quest.stages:
            trig = stage.trigger or {}
            if trig.get("type") == "has_item":
                item = trig.get("item")
                if item and item not in all_items:
                    problems.append(f"квест {qid}/{stage.id}: предмет {item!r} не добывается")

    return problems


def test_all_scenarios_are_walkable():
    failures = []
    for sc in content.scenarios().values():
        for p in _problems(sc):
            failures.append(f"{sc.id}: {p}")
    assert not failures, "\n".join(failures)
