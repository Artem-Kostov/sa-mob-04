"""Точки API стенда «Сервис мобильности». Запуск: python -m app.main"""
import os
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app import access, audit, config, partner, scenario_engine as engine, store

app = Flask(__name__)
app.json.ensure_ascii = False
STATIC = Path(__file__).parent / "static"

HR_EVENT_ROLES = {"company_admin", "operator", "system"}
DIAGNOSTICS_ROLES = {"operator", "company_admin", "system"}


def _user() -> dict:
    return access.current_user(request.headers.get("X-Demo-User"))


def _item(item_id: str) -> dict:
    if item_id not in store.ITEMS:
        raise engine.ActionRejected("unknown", f"нет объекта {item_id}")
    return store.ITEMS[item_id]


@app.errorhandler(access.AccessDenied)
def _denied(err):
    return jsonify(error=str(err)), 403


@app.errorhandler(engine.FeatureDisabled)
def _disabled(err):
    return jsonify(error=str(err)), 404


@app.errorhandler(engine.ActionRejected)
def _rejected(err):
    status = {"forbidden": 403, "conflict": 409, "rule": 422, "unknown": 404, "config": 500}[err.code]
    return jsonify(error=str(err)), status


@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.get("/api/me")
def me():
    return jsonify(_user())


def _can_read(user, item):
    if user["login"] == item["owner"] or set(user["roles"]) & access.SERVICE_ROLES:
        return True
    # Исполнитель, назначенный сценарием, видит карточки только своей инициативы.
    actions = engine.SCENARIOS[item["scenario"]].get("actions", {})
    return any(set(user["roles"]).intersection(action.get("roles", ())) for action in actions.values())


def _readable_item(user, item_id):
    item = _item(item_id)
    if not _can_read(user, item):
        audit.log("access_denied", user["login"], item_id, "denied", "чтение объекта")
        raise access.AccessDenied("недостаточно прав")
    return item


@app.get("/api/items")
def list_items():
    user = _user()
    return jsonify([store.view(item) for item in store.ITEMS.values() if _can_read(user, item)])


@app.get("/api/items/<item_id>")
def read_item(item_id):
    return jsonify(store.view(_readable_item(_user(), item_id)))


@app.get("/api/items/<item_id>/history")
def read_history(item_id):
    item = _item(item_id)
    user = _user()
    try:
        access.require_owner(user, item)
    except access.AccessDenied:
        audit.log("access_denied", user["login"], item_id, "denied", "чтение истории")
        raise
    return jsonify(audit.entries(item_id))


@app.get("/api/scenario/<item_id>")
def scenario_state(item_id):
    user = _user()
    item = _readable_item(user, item_id)
    sc = engine.SCENARIOS[item["scenario"]]
    return jsonify(scenario=sc["scenario"], title=sc.get("title", ""), state=item["state"],
                   flag=config.flag(sc["feature_flag"]), available=engine.available(item, user),
                   actions=engine.allowed_actions(item, user))


@app.post("/api/scenario/<item_id>/<action>")
def scenario_action(item_id, action):
    user = _user()
    item = _readable_item(user, item_id)
    payload = request.get_json(silent=True) or {}
    return jsonify(engine.perform(item, action, user, payload=payload))


@app.get("/api/audit")
def read_audit():
    access.require_role(_user(), access.SERVICE_ROLES)
    return jsonify(audit.entries())


# ---- корпоративный контур MOB-04: привязки, события HR и диагностика ----

@app.get("/api/corporate/status")
def corporate_status():
    """Статус корпоративных привязок, резервов и платежей (с учётом прав роли)."""
    user = _user()
    roles = set(user["roles"])
    is_privileged = bool(roles & HR_EVENT_ROLES)
    if is_privileged:
        accounts = {login: store.account_view(acc) for login, acc in store.CORPORATE_ACCOUNTS.items()}
        payments = list(store.PAYMENTS.values())
        hr_events = list(store.HR_EVENTS.values())
    elif user["login"] in store.CORPORATE_ACCOUNTS:
        acc = store.CORPORATE_ACCOUNTS[user["login"]]
        accounts = {user["login"]: store.account_view(acc)}
        payments = [p for p in store.PAYMENTS.values() if p["owner"] == user["login"]]
        hr_events = []
    elif "accountant" in roles:
        # Бухгалтер видит только агрегированные завершённые корпоративные платежи без маршрутов.
        accounts = {}
        payments = list(store.PAYMENTS.values())
        hr_events = []
    else:
        accounts, payments, hr_events = {}, [], []
    return jsonify(
        feature_flag=config.flag("FEATURE_CORPORATE_TRIP"),
        hr_freshness_min=config.hr_freshness_min(),
        accounts=accounts,
        payments=payments,
        hr_events=hr_events,
    )


@app.post("/api/corporate/hr-events")
def ingest_hr_event():
    """Приём кадрового события от имитатора HR (только company_admin / operator / system)."""
    user = _user()
    if not (set(user["roles"]) & HR_EVENT_ROLES):
        audit.log("access_denied", user["login"], "HR-EVENT", "denied", "отправка кадрового события")
        raise access.AccessDenied("Нет доступа")

    if config.flag("FEATURE_CORPORATE_TRIP") == "off":
        raise engine.FeatureDisabled("функция выключена")

    body = request.get_json(silent=True) or {}
    company_id = body.get("company_id")
    employee_ext_id = body.get("employee_ext_id")
    event_id = body.get("event_id")
    hr_revision = body.get("hr_revision")
    status = body.get("status")

    if not company_id or not employee_ext_id or not event_id:
        raise engine.ActionRejected("rule", "Укажите company_id, employee_ext_id и event_id")
    if hr_revision is None or not isinstance(hr_revision, int) or isinstance(hr_revision, bool):
        raise engine.ActionRejected("rule", "Отсутствует версия hr_revision: требуется авторитетный снимок HR")
    if status not in ("active", "dismissed"):
        raise engine.ActionRejected("rule", "Статус HR должен быть active или dismissed")

    acc = store.find_account_by_ext(company_id, employee_ext_id)
    if acc is None:
        raise engine.ActionRejected("unknown", "Корпоративная привязка не найдена")

    if config.flag("FEATURE_CORPORATE_TRIP") == "pilot" and not store.USERS[acc["login"]].get("pilot"):
        raise engine.FeatureDisabled("функция выключена")

    dedup_key = (company_id, event_id)
    if dedup_key in store.HR_EVENTS:
        audit.log("hr_event", user["login"], acc["login"], "duplicate_ignored", f"event_id={event_id}")
        return jsonify(result="duplicate_ignored", account=store.account_view(acc), cancelled_trips=[])

    if hr_revision <= acc["hr_revision"]:
        store.HR_EVENTS[dedup_key] = {
            "company_id": company_id,
            "event_id": event_id,
            "hr_revision": hr_revision,
            "status": status,
            "result": "stale_ignored",
            "at": store.now().isoformat(timespec="seconds"),
        }
        audit.log(
            "hr_event",
            user["login"],
            acc["login"],
            "stale_ignored",
            f"v{hr_revision} <= текущей v{acc['hr_revision']}",
        )
        return jsonify(result="stale_ignored", account=store.account_view(acc), cancelled_trips=[])

    acc["hr_status"] = status
    acc["hr_revision"] = hr_revision
    acc["last_hr_sync_at"] = store.now()

    cancelled_trips = []
    if status == "dismissed":
        # Явное увольнение до старта отменяет подтверждённые поездки и снимает резерв.
        # Уже начатые (STARTED) поездки завершаются по действующим правилам.
        for item in store.ITEMS.values():
            if (
                item.get("scenario") == "corporate-trip"
                and item["owner"] == acc["login"]
                and (item["state"] == "CONFIRMED" or (item["state"] == "REVIEW" and not item.get("started_at")))
            ):
                reserved_minor = store.to_minor(item.get("reserved", 0))
                if reserved_minor > 0:
                    acc["reserved"] = store.from_minor(max(0, store.to_minor(acc["reserved"]) - reserved_minor))
                item["reserved"] = 0
                item["state"] = "CANCELLED"
                item["final_type"] = "cancelled"
                item["payment_status"] = "cancelled"
                item["message"] = "Поездка отменена. Оплата компанией недоступна"
                cancelled_trips.append(item["id"])
                audit.log("cancel_trip", user["login"], item["id"], "done", f"увольнение HR v{hr_revision}, резерв снят")

    store.HR_EVENTS[dedup_key] = {
        "company_id": company_id,
        "event_id": event_id,
        "hr_revision": hr_revision,
        "status": status,
        "result": "applied",
        "at": store.now().isoformat(timespec="seconds"),
    }
    audit.log("hr_event", user["login"], acc["login"], "applied", f"status={status}, v{hr_revision}")
    return jsonify(result="applied", account=store.account_view(acc), cancelled_trips=cancelled_trips)


@app.get("/api/corporate/diagnostics")
def corporate_diagnostics():
    """Экран диагностики поддержки: сбои HR без PII и алерт при >= 3 HR_TIMEOUT за 5 минут (демо-порог)."""
    user = _user()
    if not (set(user["roles"]) & DIAGNOSTICS_ROLES):
        audit.log("access_denied", user["login"], "DIAGNOSTICS", "denied", "чтение диагностики")
        raise access.AccessDenied("недостаточно прав")
    cutoff = store.now() - timedelta(minutes=5)
    recent_timeouts = [
        ev for ev in store.DIAGNOSTICS
        if ev["code"] == "HR_TIMEOUT" and datetime.fromisoformat(ev["at"]) >= cutoff
    ]
    return jsonify(
        alert_threshold_count=3,
        alert_window_minutes=5,
        threshold_note="Демонстрационный порог для показа (производственный согласуется отдельно)",
        recent_hr_timeouts=len(recent_timeouts),
        alert_active=len(recent_timeouts) >= 3,
        events=store.DIAGNOSTICS[-20:],
    )


# ---- только для стенда: в настоящей системе таких точек не бывает ----

@app.get("/api/stand")
def stand_state():
    flags = {sc["feature_flag"]: config.flag(sc["feature_flag"]) for sc in engine.SCENARIOS.values()}
    return jsonify(domain=store.DOMAIN, users=list(store.USERS.values()), flags=flags,
                   partner_mode=config.partner_mode(), partner_timeout_ms=partner.timeout_ms(),
                   hr_freshness_min=config.hr_freshness_min(),
                   now=store.now().isoformat(timespec="seconds"))


@app.post("/api/stand")
def stand_control():
    """Переключить флаг или режим внешней системы, перемотать время, сбросить данные."""
    body = request.get_json(force=True)
    for name, value in (body.get("env") or {}).items():
        if name.startswith("FEATURE_") or name.startswith("PARTNER_") or name.startswith("HR_"):
            os.environ[name] = str(value)
    if body.get("shift_minutes"):
        store.shift_clock(int(body["shift_minutes"]))
    if body.get("reset"):
        store.reset()
        audit.clear()
    return stand_state()


if __name__ == "__main__":
    app.run(host=os.getenv("STAND_HOST", "127.0.0.1"), port=config.port())
