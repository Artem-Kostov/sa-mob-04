"""Автотесты сценария «Корпоративные поездки» (MOB-04).

Включают обязательные негативный и граничный тесты (QA) и полную проверку
требований MOB-04: права, HR-статус, версии, дубли, резерв/лимит, старт,
увольнение до/после старта, однократная оплата, сбои партнёра, флаги и аудит.
"""
from app import audit, store
from tests.helpers import as_user

MY_ITEM = "TR-101"
MY_USER = "rider_a"
PILOT_ITEM = "TR-101"
NON_PILOT_ITEM = "TR-102"
ADMIN = "company_admin"


def test_negative(client):
    """Негативный сценарий (FR-01): сумма превышает доступный корпоративный лимит на 1 копейку."""
    # Given: у rider_a лимит 2000 ₽, использовано 500 ₽, доступно 1500 ₽; стоимость поездки 1500.01 ₽
    store.ITEMS[MY_ITEM]["cost"] = 1500.01
    # When: сотрудник подтверждает корпоративную поездку
    response = client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER))
    # Then: сервер отклоняет запрос, состояние и резерв не меняются
    assert response.status_code == 422
    assert "лимит" in response.json["error"].lower()
    assert store.ITEMS[MY_ITEM]["state"] == "MARKED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 0
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 0


def test_corner_case(client):
    """Граничный сценарий (FR-01): сумма ровно равна доступному остатку лимита (1500.00 ₽)."""
    # Given: у rider_a доступно ровно 1500 ₽; стоимость поездки 1500 ₽
    store.ITEMS[MY_ITEM]["cost"] = 1500
    # When: сотрудник подтверждает корпоративную поездку
    response = client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER))
    # Then: допуск разрешён, резерв 1500 ₽, доступный остаток 0 ₽
    assert response.status_code == 200
    assert response.json["state"] == "CONFIRMED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 1500
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 1500
    status = client.get("/api/corporate/status", headers=as_user(MY_USER)).json
    assert status["accounts"][MY_USER]["available"] == 0


def test_full_corporate_trip_happy_path_and_single_payment(client, monkeypatch):
    """Сквозной сценарий (FR-01, UR-01, NFR-03): 2000 / 500 -> резерв 650 -> старт -> оплата 620 один раз."""
    # Step 1: подтверждение поездки на 650 ₽
    r1 = client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER))
    assert r1.status_code == 200
    assert r1.json["state"] == "CONFIRMED"
    acc = store.CORPORATE_ACCOUNTS[MY_USER]
    assert acc["reserved"] == 650
    assert acc["limit"] - acc["used"] - acc["reserved"] == 850

    # Step 2: повторная проверка допуска и старт
    r2 = client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER))
    assert r2.status_code == 200
    assert r2.json["state"] == "STARTED"

    # Step 3: завершение поездки на 620 ₽ в режиме duplicate — оплата должна пройти строго один раз
    monkeypatch.setenv("PARTNER_MODE", "duplicate")
    r3 = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 620},
    )
    assert r3.status_code == 200
    assert r3.json["state"] == "COMPLETED"
    item = store.ITEMS[MY_ITEM]
    assert item["final_type"] == "corporate"
    assert item["payment_status"] == "paid"
    assert item["reserved"] == 0
    assert acc["reserved"] == 0
    assert acc["used"] == 1120
    assert acc["limit"] - acc["used"] - acc["reserved"] == 880
    assert len(store.PAYMENTS) == 1
    assert store.PAYMENTS[f"{MY_ITEM}:corporate_charge"]["amount"] == 620

    # Step 4: повторный вызов завершения отклоняется (409), второй платёж не создаётся
    r4 = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 620},
    )
    assert r4.status_code == 409
    assert len(store.PAYMENTS) == 1


def test_dismissal_before_start_cancels_and_ignores_dup_and_stale(client):
    """Интеграционный сценарий (FR-03, FR-04, FR-07): увольнение v8, дубль и старая версия v7."""
    # Given: поездка подтверждена, резерв 650 ₽, HR статус active v7
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert store.ITEMS[MY_ITEM]["state"] == "CONFIRMED"
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 650

    # When: приходит событие увольнения v8 от company_admin
    dismiss_payload = {
        "company_id": "ACME-01",
        "employee_ext_id": "EMP-001",
        "event_id": "hr-evt-8",
        "hr_revision": 8,
        "status": "dismissed",
    }
    ev1 = client.post("/api/corporate/hr-events", headers=as_user(ADMIN), json=dismiss_payload)
    assert ev1.status_code == 200
    assert ev1.json["result"] == "applied"
    assert MY_ITEM in ev1.json["cancelled_trips"]

    # Then: поездка отменена, резерв снят (0 ₽), статус уволен v8
    assert store.ITEMS[MY_ITEM]["state"] == "CANCELLED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 0
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 0
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_status"] == "dismissed"
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_revision"] == 8

    # When: приходит дубликат того же события
    ev2 = client.post("/api/corporate/hr-events", headers=as_user(ADMIN), json=dismiss_payload)
    assert ev2.status_code == 200
    assert ev2.json["result"] == "duplicate_ignored"

    # When: приходит более старое событие v7 со статусом active
    stale_payload = {
        "company_id": "ACME-01",
        "employee_ext_id": "EMP-001",
        "event_id": "hr-evt-7-late",
        "hr_revision": 7,
        "status": "active",
    }
    ev3 = client.post("/api/corporate/hr-events", headers=as_user(ADMIN), json=stale_payload)
    assert ev3.status_code == 200
    assert ev3.json["result"] == "stale_ignored"
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_status"] == "dismissed"
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_revision"] == 8

    # When: попытка старта отменённой поездки отклоняется
    r_start = client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER))
    assert r_start.status_code == 409


def test_dismissal_after_start_allows_completion(client):
    """Уволенный сотрудник уже начатую поездку завершает по действующим правилам."""
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200

    ev = client.post(
        "/api/corporate/hr-events",
        headers=as_user(ADMIN),
        json={
            "company_id": "ACME-01",
            "employee_ext_id": "EMP-001",
            "event_id": "hr-evt-9",
            "hr_revision": 9,
            "status": "dismissed",
        },
    )
    assert ev.status_code == 200
    assert ev.json["cancelled_trips"] == []
    assert store.ITEMS[MY_ITEM]["state"] == "STARTED"

    done = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 620},
    )
    assert done.status_code == 200
    assert done.json["state"] == "COMPLETED"
    assert store.ITEMS[MY_ITEM]["payment_status"] == "paid"


def test_stale_hr_blocks_new_confirm_and_preserves_reserve_on_start(client):
    """Устаревшие данные HR (> 5 мин): новый заказ без резерва, подтверждённый сохраняет резерв."""
    # Сначала подтверждаем TR-101, пока HR свежий
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 650

    # Перематываем серверные часы на 6 минут (> порога 5 минут)
    store.shift_clock(6)

    # Попытка старта TR-101 отклоняется, но состояние CONFIRMED и резерв 650 ₽ сохраняются
    r_start = client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER))
    assert r_start.status_code == 422
    assert "устарел" in r_start.json["error"].lower() or "проверить" in r_start.json["error"].lower()
    assert store.ITEMS[MY_ITEM]["state"] == "CONFIRMED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 650
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 650

    # Новый заказ (TR-102, если дать достаточно лимита) не подтверждается и резерв не создаётся
    store.CORPORATE_ACCOUNTS["rider_b"]["limit"] = 2000
    r_new = client.post(f"/api/scenario/{NON_PILOT_ITEM}/check_policy", headers=as_user("rider_b"))
    assert r_new.status_code == 422
    assert store.ITEMS[NON_PILOT_ITEM]["state"] == "MARKED"
    assert store.ITEMS[NON_PILOT_ITEM]["reserved"] == 0


def test_partner_timeout_and_down_block_payment_and_preserve_reserve(client, monkeypatch):
    """Таймаут и недоступность партнёра не разрешают оплату и сохраняют резерв до сверки."""
    monkeypatch.setenv("PARTNER_TIMEOUT_MS", "2000")
    monkeypatch.setenv("PARTNER_SLOW_LATENCY_MS", "5000")

    # 1. Таймаут при check_policy -> остаётся MARKED, резерва нет
    monkeypatch.setenv("PARTNER_MODE", "slow")
    r_chk = client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER))
    assert r_chk.status_code == 200
    assert r_chk.json["result"] == "fallback"
    assert store.ITEMS[MY_ITEM]["state"] == "MARKED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 0

    # 2. Восстанавливаем партнёра, подтверждаем поездку (резерв 650 ₽)
    monkeypatch.setenv("PARTNER_MODE", "ok")
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert store.ITEMS[MY_ITEM]["reserved"] == 650

    # 3. Временный сбой (down) при старте -> остаётся CONFIRMED, резерв сохранён
    monkeypatch.setenv("PARTNER_MODE", "down")
    r_start = client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER))
    assert r_start.status_code == 200
    assert r_start.json["result"] == "fallback"
    assert store.ITEMS[MY_ITEM]["state"] == "CONFIRMED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 650

    # 4. Стартуем при ok, затем таймаут на complete_trip -> оплата НЕ разрешена, остаётся STARTED, резерв сохранён
    monkeypatch.setenv("PARTNER_MODE", "ok")
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200
    monkeypatch.setenv("PARTNER_MODE", "slow")
    r_comp = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 620},
    )
    assert r_comp.status_code == 200
    assert r_comp.json["result"] == "fallback"
    assert store.ITEMS[MY_ITEM]["state"] == "STARTED"
    assert store.ITEMS[MY_ITEM]["payment_status"] == "pending_reconciliation"
    assert store.ITEMS[MY_ITEM]["reserved"] == 650
    assert len(store.PAYMENTS) == 0


def test_partner_bad_data_blocks_payment_and_sends_to_review(client, monkeypatch):
    """Некорректный ответ партнёра (bad_data) не разрешает оплату и переводит заказ в REVIEW."""
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200

    monkeypatch.setenv("PARTNER_MODE", "bad_data")
    r = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 620},
    )
    assert r.status_code == 200
    assert r.json["result"] == "review"
    assert store.ITEMS[MY_ITEM]["state"] == "REVIEW"
    assert store.ITEMS[MY_ITEM]["payment_status"] == "manual_review"
    assert len(store.PAYMENTS) == 0


def test_actual_cost_above_reserve_goes_to_reconciliation_without_charge(client):
    """Если фактическая стоимость превысила резерв — автоматического списания нет, заказ уходит в REVIEW."""
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200

    r = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 900},
    )
    assert r.status_code == 200
    assert r.json["result"] == "review"
    assert store.ITEMS[MY_ITEM]["state"] == "REVIEW"
    assert store.ITEMS[MY_ITEM]["payment_status"] == "over_reserve_review"
    assert len(store.PAYMENTS) == 0


def test_hr_event_access_control_and_audit(client):
    """Сотрудник не может отправлять кадровые события: 403, запись в аудит, данные не меняются."""
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    r = client.post(
        "/api/corporate/hr-events",
        headers=as_user(MY_USER),
        json={
            "company_id": "ACME-01",
            "employee_ext_id": "EMP-001",
            "event_id": "hr-evt-unauth",
            "hr_revision": 8,
            "status": "dismissed",
        },
    )
    assert r.status_code == 403
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_status"] == "active"
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 650
    assert any(row["event"] == "access_denied" and row["user"] == MY_USER for row in audit.entries())


def test_missing_hr_revision_rejected(client):
    """Событие HR без версии отклоняется (422) и не меняет статус."""
    r = client.post(
        "/api/corporate/hr-events",
        headers=as_user(ADMIN),
        json={
            "company_id": "ACME-01",
            "employee_ext_id": "EMP-001",
            "event_id": "hr-evt-no-rev",
            "status": "active",
        },
    )
    assert r.status_code == 422
    assert store.CORPORATE_ACCOUNTS[MY_USER]["hr_revision"] == 7


def test_feature_flag_off_pilot_on(client, monkeypatch):
    """Проверка режимов флага FEATURE_CORPORATE_TRIP: off, pilot, on."""
    # off -> недоступно никому
    monkeypatch.setenv("FEATURE_CORPORATE_TRIP", "off")
    assert client.post(f"/api/scenario/{PILOT_ITEM}/check_policy", headers=as_user("rider_a")).status_code == 404
    assert client.post(f"/api/scenario/{NON_PILOT_ITEM}/check_policy", headers=as_user("rider_b")).status_code == 404

    # pilot -> доступно TR-101 (pilot=true), закрыто TR-102 (pilot=false)
    monkeypatch.setenv("FEATURE_CORPORATE_TRIP", "pilot")
    assert client.post(f"/api/scenario/{PILOT_ITEM}/check_policy", headers=as_user("rider_a")).status_code == 200
    assert client.post(f"/api/scenario/{NON_PILOT_ITEM}/check_policy", headers=as_user("rider_b")).status_code == 404

    # on -> открыто и для непилотного объекта (с достаточным лимитом)
    store.CORPORATE_ACCOUNTS["rider_b"]["limit"] = 2000
    monkeypatch.setenv("FEATURE_CORPORATE_TRIP", "on")
    assert client.post(f"/api/scenario/{NON_PILOT_ITEM}/check_policy", headers=as_user("rider_b")).status_code == 200


def test_hr_timeout_alert_threshold_and_no_pii(client, monkeypatch):
    """3 таймаута HR за 5 минут поднимают сигнал поддержки без PII/внешних ID в диагностике."""
    monkeypatch.setenv("PARTNER_MODE", "slow")
    monkeypatch.setenv("PARTNER_TIMEOUT_MS", "2000")
    monkeypatch.setenv("PARTNER_SLOW_LATENCY_MS", "5000")

    for _ in range(3):
        r = client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER))
        assert r.status_code == 200
        assert r.json["result"] == "fallback"

    diag = client.get("/api/corporate/diagnostics", headers=as_user("operator")).json
    assert diag["alert_active"] is True
    assert diag["recent_hr_timeouts"] >= 3
    last_err = diag["events"][-1]
    assert last_err["code"] == "HR_TIMEOUT"
    assert "request_id" in last_err
    assert last_err["duration_ms"] == 5000
    serialized = str(last_err)
    assert "EMP-001" not in serialized
    assert "Аня" not in serialized


def test_dismissal_cancels_unstarted_review_trip_but_keeps_started_review(client, monkeypatch):
    """Увольнение отменяет REVIEW до старта и снимает резерв, но не отменяет начатую поездку в REVIEW."""
    # Часть 1: REVIEW до старта (bad_data при start_trip) — started_at не задан, резерв 650 ₽.
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert store.ITEMS[MY_ITEM]["state"] == "CONFIRMED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 650

    monkeypatch.setenv("PARTNER_MODE", "bad_data")
    r_bad = client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER))
    assert r_bad.status_code == 200
    assert store.ITEMS[MY_ITEM]["state"] == "REVIEW"
    assert "started_at" not in store.ITEMS[MY_ITEM]
    assert store.ITEMS[MY_ITEM]["reserved"] == 650

    ev1 = client.post(
        "/api/corporate/hr-events",
        headers=as_user(ADMIN),
        json={
            "company_id": "ACME-01",
            "employee_ext_id": "EMP-001",
            "event_id": "hr-evt-rev-dismiss",
            "hr_revision": 8,
            "status": "dismissed",
        },
    )
    assert ev1.status_code == 200
    assert MY_ITEM in ev1.json["cancelled_trips"]
    assert store.ITEMS[MY_ITEM]["state"] == "CANCELLED"
    assert store.ITEMS[MY_ITEM]["reserved"] == 0
    assert store.CORPORATE_ACCOUNTS[MY_USER]["reserved"] == 0

    # Часть 2: REVIEW после старта (факт > резерва при complete_trip) — started_at задан.
    store.reset()
    monkeypatch.setenv("PARTNER_MODE", "ok")
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200
    assert "started_at" in store.ITEMS[MY_ITEM]

    r_over = client.post(
        f"/api/scenario/{MY_ITEM}/complete_trip",
        headers=as_user(MY_USER),
        json={"actual_cost": 900},
    )
    assert r_over.status_code == 200
    assert store.ITEMS[MY_ITEM]["state"] == "REVIEW"

    ev2 = client.post(
        "/api/corporate/hr-events",
        headers=as_user(ADMIN),
        json={
            "company_id": "ACME-01",
            "employee_ext_id": "EMP-001",
            "event_id": "hr-evt-started-rev-dismiss",
            "hr_revision": 8,
            "status": "dismissed",
        },
    )
    assert ev2.status_code == 200
    assert ev2.json["cancelled_trips"] == []
    assert store.ITEMS[MY_ITEM]["state"] == "REVIEW"


def test_billing_timeout_does_not_trigger_hr_timeout_alert(client, monkeypatch):
    """Таймауты billing.charge пишут PARTNER_TIMEOUT и не поднимают алерт HR_TIMEOUT."""
    monkeypatch.setenv("PARTNER_MODE", "ok")
    assert client.post(f"/api/scenario/{MY_ITEM}/check_policy", headers=as_user(MY_USER)).status_code == 200
    assert client.post(f"/api/scenario/{MY_ITEM}/start_trip", headers=as_user(MY_USER)).status_code == 200

    monkeypatch.setenv("PARTNER_MODE", "slow")
    monkeypatch.setenv("PARTNER_TIMEOUT_MS", "2000")
    monkeypatch.setenv("PARTNER_SLOW_LATENCY_MS", "5000")
    for _ in range(3):
        r = client.post(
            f"/api/scenario/{MY_ITEM}/complete_trip",
            headers=as_user(MY_USER),
            json={"actual_cost": 620},
        )
        assert r.status_code == 200
        assert r.json["result"] == "fallback"

    assert len(store.PAYMENTS) == 0
    diag = client.get("/api/corporate/diagnostics", headers=as_user("operator")).json
    assert diag["events"][-1]["code"] == "PARTNER_TIMEOUT"
    assert diag["recent_hr_timeouts"] == 0
    assert diag["alert_active"] is False
