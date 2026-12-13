import dataclasses

import pytest
from fastapi.testclient import TestClient

from dc import api, config, factory


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("KOSTYL_API_KEY", raising=False)
    test_settings = dataclasses.replace(
        config.settings,
        db_path=tmp_path / "api.sqlite3",
        gm_impl=".kostyl/offline_demo.py:DemoGameMaster",
        world_impl=".kostyl/damir_world.py:CloudWorldGenerator",
        chat_impl="core",
        mcp_inmemory=True,
        worldgen=True,
        seed="42",
    )
    monkeypatch.setattr(api, "settings", test_settings)
    monkeypatch.setattr(factory, "settings", test_settings)
    with TestClient(api.app) as test_client:
        yield test_client


def create(client, **body):
    response = client.post("/api/campaigns", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_catalog(client):
    health = client.get("/api/health").json()
    assert health["ok"] is True
    assert health["gm"]["provider"] == "demo"
    assert health["worldgen"]["available"] is True
    catalog = client.get("/api/catalog").json()
    assert len(catalog["heroes"]) == 4
    assert len(catalog["scenarios"]) == 2
    assert catalog["scenarios"][0]["difficulty"]["bram"] == "средне"


def test_campaign_lifecycle_and_rules_persisted(client):
    created = create(client, hero="bram", scenario="missing_sister")
    cid = created["id"]
    campaign = client.get(f"/api/campaigns/{cid}").json()
    assert campaign["name"] == "Пропавшая сестра"
    assert campaign["state"]["location"]["id"] == "hall"
    assert campaign["mode"] == "multi"

    with client.stream("POST", f"/api/campaigns/{cid}/turn",
                       json={"action": "Спускаюсь в погреб", "mode": "multi"},
                       headers={"accept": "text/event-stream"}) as response:
        assert response.status_code == 200
        events = [line.split(":", 1)[1].strip() for line in response.iter_lines()
                  if line.startswith("event:")]
    assert "stage" in events and "tool" in events and "done" in events

    campaign = client.get(f"/api/campaigns/{cid}").json()
    assert campaign["state"]["location"]["id"] == "cellar"
    last = campaign["turns"][-1]
    assert last["rules"], "цитаты правил должны сохраняться в журнале ходов"
    assert any(rule["id"] == "movement.locations" for rule in last["rules"])

    journal = client.get(f"/api/campaigns/{cid}/journal").json()
    assert any(event["kind"] == "tool" for event in journal)

    turn = client.post(f"/api/campaigns/{cid}/turn",
                       json={"action": "Атакую гоблина длинным мечом", "mode": "multi"}).json()
    assert turn["verdict"] in ("allowed", "partial", "denied")
    assert turn["state"]["character"]["hp"]["max"] == 28

    assert client.delete(f"/api/campaigns/{cid}").json()["deleted"] is True
    assert client.get(f"/api/campaigns/{cid}").status_code == 404


def test_generate_world_fallback(client):
    created = create(client, hero="lira", brief="Затопленная шахта под портом, культисты ищут реликвию")
    assert created["generated"] is True
    campaign = client.get(f"/api/campaigns/{created['id']}").json()
    assert campaign["world"]["id"].startswith("gen_")
    assert len(campaign["world"]["locations"]) >= 5
    assert campaign["state"]["character"]["class"] == "wizard"


def test_rules_search_and_errors(client):
    rules = client.get("/api/rules", params={"query": "зелье лечения"}).json()
    assert rules and any(rule["id"] == "items.healing-potion" for rule in rules)
    assert client.get("/api/rules/items.healing-potion").status_code == 200
    assert client.get("/api/rules/nope.nope").status_code == 404
    assert client.post("/api/campaigns", json={"hero": "nobody"}).status_code == 400
    assert client.get("/api/campaigns/nope").status_code == 404


def test_single_mode_turn(client):
    cid = create(client, hero="lira", scenario="stolen_grimoire")["id"]
    turn = client.post(f"/api/campaigns/{cid}/turn",
                       json={"action": "Осматриваюсь внимательно", "mode": "single"}).json()
    assert turn["mode"] == "single"
    assert turn["verdict"] in ("allowed", "partial", "denied")
