"""Сценарии должны быть проходимы и иметь логический финал.

Проверяется: достижимость всех локаций (запертые двери открываются только найденным ключом),
валидность выходов и достижимость/добываемость всех стадий квестов (цель сценария).
"""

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

    # 3) все предметы, которые вообще можно добыть
    all_items: set[str] = set()
    for loc in locs.values():
        all_items.update(_items_in(loc))

    # 4) квесты — логический финал сценария
    if not sc.quests:
        problems.append("нет квестов — нет логического финала")
    for qid, quest in sc.quests.items():
        if not quest.stages:
            problems.append(f"квест {qid}: нет стадий")
            continue
        flags_set: set[str] = set()
        for stage in quest.stages:
            trig = stage.trigger or {}
            t = trig.get("type")
            if t == "has_item":
                item = trig.get("item")
                if item and item not in all_items:
                    problems.append(f"квест {qid}/{stage.id}: предмет {item!r} не добывается")
            elif t == "at_location":
                target = trig.get("location")
                if target not in locs:
                    problems.append(f"квест {qid}/{stage.id}: локация {target!r} не существует")
                elif target not in reachable:
                    problems.append(f"квест {qid}/{stage.id}: локация {target!r} недостижима")
            elif t == "has_flag":
                flag = trig.get("flag")
                if flag and flag not in flags_set:
                    problems.append(f"квест {qid}/{stage.id}: флаг {flag!r} не ставится предыдущей стадией")
            if stage.set_flag:
                flags_set.add(stage.set_flag)

    return problems


def test_all_scenarios_have_walkable_finale():
    failures = []
    for sc in content.scenarios().values():
        for p in _problems(sc):
            failures.append(f"{sc.id}: {p}")
    assert not failures, "\n".join(failures)
