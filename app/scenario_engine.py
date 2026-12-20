"""Движок сценариев: читает scenarios/*.yaml и выполняет действия по описанным там правилам."""
from pathlib import Path
from uuid import uuid4

import yaml

from app import audit, config, partner, rules, store

SCENARIOS: dict = {}


class FeatureDisabled(Exception):
    pass


class ActionRejected(Exception):
    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code            # forbidden | conflict | rule | unknown | config


def load() -> None:
    """Прочитать и проверить все файлы сценариев. Ошибка в YAML видна сразу, при запуске."""
    SCENARIOS.clear()
    for path in sorted((Path(__file__).parent.parent / "scenarios").glob("*.yaml")):
        sc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, action in (sc.get("actions") or {}).items():
            targets = action["from"] + [action["to"], action.get("on_fail"), action.get("on_bad_data")]
            unknown = [s for s in targets if s and s not in sc["states"]]
            if unknown:
                raise ValueError(f"{path.name}: в действии {name} есть состояния не из списка states: {unknown}")
        SCENARIOS[sc["scenario"]] = sc


def available(item: dict, user: dict) -> bool:
    """Доступен ли сценарий: off — никому, pilot — только пилоту, on — всем."""
    mode = config.flag(SCENARIOS[item["scenario"]]["feature_flag"])
    if mode == "pilot":
        return bool(item.get("pilot") or user.get("pilot"))
    return mode == "on"


def _has_role(user: dict, item: dict, roles) -> bool:
    if "owner" in roles and item["owner"] == user["login"]:
        return True
    return bool(set(user["roles"]) & set(roles))


def _audit(sc: dict, event: str, user: dict, item: dict, result: str, details: str = "") -> None:
    if event in (sc.get("audit") or []):          # в журнал попадает только то, что перечислено в сценарии
        audit.log(event, user["login"], item["id"], result, details)


def _record_diagnostic(code: str, operation: str, duration_ms: int) -> dict:
    """Санитизированная диагностика без имён, маршрутов и внешних ID сотрудников."""
    entry = {
        "at": store.now().isoformat(timespec="seconds"),
        "code": code,
        "request_id": f"req-{uuid4().hex[:8]}",
        "duration_ms": duration_ms,
        "operation": operation,
    }
    store.DIAGNOSTICS.append(entry)
    return entry


def _apply_corporate_effect(item: dict, name: str, payload: dict) -> str:
    """Доменные эффекты корпоративной поездки: резерв, старт, однократная оплата, отмена."""
    acc = store.CORPORATE_ACCOUNTS.get(item["owner"])
    if not acc:
        return ""
    if name == "check_policy":
        cost_minor = store.to_minor(item["cost"])
        acc["reserved"] = store.from_minor(store.to_minor(acc["reserved"]) + cost_minor)
        item["reserved"] = item["cost"]
        item["payment_status"] = "reserved"
        item["message"] = "Оплата компанией"
        return f"резерв {item['cost']} ₽"
    if name == "start_trip":
        item["started_at"] = store.now().isoformat(timespec="seconds")
        item["message"] = "Поездка начата"
        return "старт подтверждён"
    if name == "complete_trip":
        actual = payload.get("actual_cost", item.get("actual_cost", item["cost"]))
        op_key = f"{item['id']}:corporate_charge"
        if op_key not in store.PAYMENTS:
            reserved_minor = store.to_minor(item.get("reserved", 0))
            actual_minor = store.to_minor(actual)
            acc["reserved"] = store.from_minor(max(0, store.to_minor(acc["reserved"]) - reserved_minor))
            acc["used"] = store.from_minor(store.to_minor(acc["used"]) + actual_minor)
            store.PAYMENTS[op_key] = {
                "operation_key": op_key,
                "trip_id": item["id"],
                "owner": item["owner"],
                "amount": actual,
                "status": "confirmed",
                "at": store.now().isoformat(timespec="seconds"),
            }
        item["reserved"] = 0
        item["actual_cost"] = actual
        item["operation_key"] = op_key
        item["payment_status"] = "paid"
        item["final_type"] = "corporate"
        item["completed_at"] = store.now().isoformat(timespec="seconds")
        item["message"] = f"Оплата компанией подтверждена ({actual} ₽)"
        return f"оплата {actual} ₽, ключ {op_key}"
    if name == "cancel_trip":
        reserved_minor = store.to_minor(item.get("reserved", 0))
        if reserved_minor > 0:
            acc["reserved"] = store.from_minor(max(0, store.to_minor(acc["reserved"]) - reserved_minor))
        item["reserved"] = 0
        item["final_type"] = "cancelled"
        item["payment_status"] = "cancelled"
        item["message"] = "Поездка отменена. Оплата компанией недоступна"
        return "резерв снят"
    return ""


def allowed_actions(item: dict, user: dict) -> list:
    sc = SCENARIOS[item["scenario"]]
    if not available(item, user):
        return []
    return [name for name, a in (sc.get("actions") or {}).items()
            if item["state"] in a["from"] and _has_role(user, item, a.get("roles", []))]


def perform(item: dict, name: str, user: dict, payload: dict | None = None) -> dict:
    payload = payload or {}
    sc = SCENARIOS[item["scenario"]]
    if not available(item, user):
        raise FeatureDisabled("функция выключена")
    action = (sc.get("actions") or {}).get(name)
    if action is None:
        raise ActionRejected("unknown", f"в сценарии нет действия {name}")
    if not _has_role(user, item, action.get("roles", [])):
        _audit(sc, "access_denied", user, item, "denied", name)
        raise ActionRejected("forbidden", "недостаточно прав для этого действия")
    if item["state"] not in action["from"]:
        text = "уже выполнено" if item["state"] == action["to"] else f"действие недоступно в состоянии {item['state']}"
        raise ActionRejected("conflict", text)
    if action.get("guard"):
        guard = getattr(rules, action["guard"], None)
        if guard is None:
            raise ActionRejected("config", f"в app/rules.py нет правила {action['guard']}")
        ok, reason = guard(item, user)
        if not ok:
            _audit(sc, name, user, item, "rejected", reason)
            raise ActionRejected("rule", reason)

    # Особая проверка MOB-04: фактическая сумма выше резерва -> ручная сверка без списания.
    if item["scenario"] == "corporate-trip" and name == "complete_trip":
        actual = payload.get("actual_cost", item.get("actual_cost", item["cost"]))
        if store.to_minor(actual) <= 0:
            raise ActionRejected("rule", "Фактическая стоимость должна быть больше 0")
        if store.to_minor(actual) > store.to_minor(item.get("reserved", 0)):
            item["actual_cost"] = actual
            item["state"] = "REVIEW"
            item["payment_status"] = "over_reserve_review"
            item["message"] = "Итоговая стоимость превысила резерв. Требуется сверка, автоматического списания нет"
            _audit(sc, name, user, item, "review", f"факт {actual} ₽ > резерв {item.get('reserved', 0)} ₽")
            return {"result": "review", "state": item["state"], "message": item["message"]}

    deliveries = 1
    if action.get("calls"):
        try:
            answer = partner.call(action["calls"], item)
        except partner.PartnerError as err:
            diag = _record_diagnostic(err.code, action["calls"], err.duration_ms)
            item["state"] = action.get("on_fail", item["state"])       # запасной путь
            if item["scenario"] == "corporate-trip":
                if name == "complete_trip":
                    item["payment_status"] = "pending_reconciliation"
                    item["message"] = "Не удалось подтвердить оплату. Резерв сохранён до сверки"
                else:
                    item["message"] = "Не удалось проверить оплату компанией. Повторите позже"
            _audit(sc, name, user, item, "fallback", f"{err.code} ({diag['request_id']}, {err.duration_ms} мс)")
            return {
                "result": "fallback",
                "state": item["state"],
                "code": err.code,
                "request_id": diag["request_id"],
                "message": f"{err}. Попробуйте ещё раз позже",
            }
        if answer["suspicious"] and action.get("on_bad_data"):
            diag = _record_diagnostic("PARTNER_BAD_DATA", action["calls"], answer["waited_ms"])
            item["state"] = action["on_bad_data"]                      # сомнительные данные — на ручной разбор
            if item["scenario"] == "corporate-trip":
                if name == "complete_trip":
                    item["payment_status"] = "manual_review"
                item["message"] = "Некорректный ответ партнёра: оплата не разрешена, требуется сверка"
            _audit(sc, name, user, item, "review", f"PARTNER_BAD_DATA ({diag['request_id']})")
            return {"result": "review", "state": item["state"], "message": "нужна ручная проверка"}
        deliveries = answer["deliveries"]
    applied = 0
    extra_details = ""
    for _ in range(deliveries):                                        # событие могло прийти дважды
        if item["state"] in action["from"]:
            for field, delta in (action.get("add") or {}).items():
                item[field] = item.get(field, 0) + delta
            if item["scenario"] == "corporate-trip":
                extra_details = _apply_corporate_effect(item, name, payload)
            item["state"] = action["to"]
            applied += 1
    details = f"применено раз: {applied}" + (f"; {extra_details}" if extra_details else "")
    _audit(sc, name, user, item, "done", details)
    return {"result": "done", "state": item["state"], "applied": applied}


load()
