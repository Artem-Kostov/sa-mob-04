"""Поведение при проблемах с внешней системой. Режим задаётся настройкой PARTNER_MODE."""
import pytest

from app import store
from tests.helpers import as_user

OWNER = "rider_a"


def test_partner_down_keeps_item_and_explains(client, monkeypatch):
    # Given: внешняя система недоступна
    monkeypatch.setenv("PARTNER_MODE", "down")
    # When: владелец подтверждает заявку
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: пользователь получает понятный ответ, заявка остаётся в NEW и её можно повторить
    assert response.status_code == 200
    assert response.json["result"] == "fallback"
    assert response.json["state"] == "NEW"


def test_bad_data_goes_to_manual_review(client, monkeypatch):
    monkeypatch.setenv("PARTNER_MODE", "bad_data")
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    assert response.json["state"] == "MANUAL_REVIEW"


def test_duplicate_event_is_applied_once_when_state_changes(client, monkeypatch):
    # Given: внешняя система присылает событие дважды
    monkeypatch.setenv("PARTNER_MODE", "duplicate")
    # When: действие меняет состояние заявки
    client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: повтор отброшен — состояние уже другое
    assert store.ITEMS["SAMPLE-1"]["approved_count"] == 1


def test_duplicate_event_is_applied_twice_when_state_does_not_change(client, monkeypatch):
    # Этот тест фиксирует риск: действие, которое не меняет состояние, при повторе применяется дважды.
    monkeypatch.setenv("PARTNER_MODE", "duplicate")
    client.post("/api/scenario/SAMPLE-1/remind", headers=as_user(OWNER))
    assert store.ITEMS["SAMPLE-1"]["reminders"] == 2


def test_slow_partner_hits_timeout(client, monkeypatch):
    # Given: внешняя система отвечает 5 секунд, а ждать мы готовы 2
    monkeypatch.setenv("PARTNER_MODE", "slow")
    monkeypatch.setenv("PARTNER_TIMEOUT_MS", "2000")
    # When: владелец подтверждает заявку
    response = client.post("/api/scenario/SAMPLE-1/approve", headers=as_user(OWNER))
    # Then: срабатывает запасной путь
    assert response.json["result"] == "fallback"
    assert response.json["state"] == "NEW"
