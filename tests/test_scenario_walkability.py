"""Сценарии должны быть проходимы и иметь логический финал (завязка → сюжет → конец)."""

from dc import content


def test_all_scenarios_have_walkable_finale():
    failures = []
    for sc in content.scenarios().values():
        for p in content.scenario_walkability(sc):
            failures.append(f"{sc.id}: {p}")
    assert not failures, "\n".join(failures)
