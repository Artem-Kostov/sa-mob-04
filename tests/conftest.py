import pytest

from app import audit, scenario_engine, store
from app.main import app


@pytest.fixture
def client(monkeypatch):
    """Чистый стенд перед каждым тестом: исходные данные, все сценарии включены,
    внешняя система исправна. Настройки внутри теста меняются через monkeypatch.setenv."""
    for name in ("PARTNER_MODE", "PARTNER_TIMEOUT_MS", "PARTNER_SLOW_LATENCY_MS"):
        monkeypatch.delenv(name, raising=False)
    for sc in scenario_engine.SCENARIOS.values():
        monkeypatch.setenv(sc["feature_flag"], "on")
    store.reset()
    audit.clear()
    return app.test_client()
