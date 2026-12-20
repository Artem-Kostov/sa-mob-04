"""Готовые тесты базовой системы и сценария-образца (scenarios/_sample.yaml).
Это образец для ваших тестов: каждый читается как Given / When / Then."""
from app import scenario_engine, store
from tests.helpers import as_user

OWNER = "rider_a"          # владелец объекта SAMPLE-1, участник пилота
STRANGER = "rider_b"    # другой пользователь, владелец SAMPLE-2


def test_health(client):
    assert client.get("/health").status_code == 200


def test_scenarios_are_valid(client):
    # Если этот тест упал — в одном из файлов scenarios/*.yaml ошибка: читайте сообщение.
    scenario_engine.load()
    assert "sample-request" in scenario_engine.SCENARIOS


def test_owner_reads_own_item(client):
    response = client.get("/api/items/SAMPLE-1", headers=as_user(OWNER))
    assert response.status_code == 200
    assert response.json["owner"] == OWNER


def test_list_shows_only_own_items(client):
    items = client.get("/api/items", headers=as_user(STRANGER)).json
    assert all(item["owner"] == STRANGER for item in items)


def test_happy_path(client):
    # Given: заявка в состоянии NEW, лимит не исчерпан
    # When: владелец подтверждает заявку
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: заявка подтверждена
    assert response.status_code == 200
    assert response.json["state"] == "APPROVED"


def test_rule_rejects_when_limit_reached(client):
    # Given: лимит уже исчерпан
    store.ITEMS["SAMPLE-1"]["used"] = store.ITEMS["SAMPLE-1"]["limit"]
    # When: владелец подтверждает заявку
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: правило отклоняет действие и объясняет причину, состояние не меняется
    assert response.status_code == 422
    assert "лимит" in response.json["error"]
    assert store.ITEMS["SAMPLE-1"]["state"] == "NEW"


def test_action_is_not_repeated(client):
    # Given: заявка уже подтверждена
    client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # When: приходит повторный запрос
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: второй раз действие не выполняется
    assert response.status_code == 409
    assert response.json["error"] == "уже выполнено"


def test_wrong_role_cannot_act(client):
    # When: чужой пользователь пытается подтвердить заявку
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(STRANGER))
    # Then: отказ
    assert response.status_code == 403


def test_flag_off_disables_scenarios_but_not_base_system(client, monkeypatch):
    # Given: все сценарии выключены
    for sc in scenario_engine.SCENARIOS.values():
        monkeypatch.setenv(sc["feature_flag"], "off")
    # When / Then: любое действие сценария отвечает «функция выключена»...
    for item in store.ITEMS.values():
        response = client.post(f"/api/scenario/{item['id']}/any", headers=as_user(item["owner"]))
        assert response.status_code == 404
        assert response.json["error"] == "функция выключена"
    # ...а базовая система работает как раньше
    assert client.get("/api/items/SAMPLE-1", headers=as_user(OWNER)).status_code == 200


def test_pilot_flag_opens_scenario_only_for_pilot(client, monkeypatch):
    # Given: сценарий-образец в режиме пилота; SAMPLE-1 в пилоте, SAMPLE-2 и его владелец — нет
    monkeypatch.setenv("FEATURE_SAMPLE", "pilot")
    # Then: пилотный объект доступен, остальные — нет
    assert client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER)).status_code == 200
    assert client.post("/api/scenario/SAMPLE-2/approve", headers=as_user(STRANGER)).status_code == 404
