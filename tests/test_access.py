"""Контроль доступа."""
import pytest

from app import audit
from tests.helpers import as_user

OWNER = "rider_a"
STRANGER = "rider_b"
SERVICE = "operator"     # служебная роль: ей чужие объекты доступны по работе


def test_history_is_protected(client):
    # Образец: история действий по чужому объекту закрыта
    response = client.get("/api/items/SAMPLE-1/history", headers=as_user(STRANGER))
    assert response.status_code == 403


def test_service_role_reads_any_item(client):
    assert client.get("/api/items/SAMPLE-1", headers=as_user(SERVICE)).status_code == 200


def test_stranger_cannot_read_item(client):
    # Given: объект SAMPLE-1 принадлежит другому пользователю
    # When: чужой пользователь запрашивает его по идентификатору
    response = client.get("/api/items/SAMPLE-1", headers=as_user(STRANGER))
    # Then: отказ, а попытка записана в журнал аудита
    assert response.status_code == 403
    assert any(row["event"] == "access_denied" and row["user"] == STRANGER for row in audit.entries("SAMPLE-1"))


def test_my_scenario_audits_denied_action(client):
    from app import scenario_engine as engine, store

    scenario_id = "corporate-trip"
    item = next(i for i in store.ITEMS.values() if i["scenario"] == scenario_id)
    scenario = engine.SCENARIOS[scenario_id]
    action = next(name for name, cfg in scenario["actions"].items() if item["state"] in cfg["from"])
    visitor = {"login": "test-visitor", "roles": [], "pilot": False}
    before = item["state"]
    with pytest.raises(engine.ActionRejected) as rejection:
        engine.perform(item, action, visitor)
    assert rejection.value.code == "forbidden"
    assert item["state"] == before
    assert any(row["event"] == "access_denied" and row["user"] == visitor["login"]
               and row["result"] == "denied" for row in audit.entries(item["id"]))
