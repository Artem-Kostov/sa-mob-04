"""Учебные данные стенда. Базы данных нет: всё загружается из data/seed.json
в память и сбрасывается при перезапуске."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SEED = json.loads((Path(__file__).parent / "data" / "seed.json").read_text(encoding="utf-8"))
DOMAIN: dict = _SEED["domain"]
USERS: dict = {}
ITEMS: dict = {}
CORPORATE_ACCOUNTS: dict = {}
HR_EVENTS: dict = {}          # ключ: (company_id, event_id) -> запись события
PAYMENTS: dict = {}           # ключ: operation_key -> запись платежа
DIAGNOSTICS: list = []        # санитизированный журнал ошибок внешних систем (без PII)
_shift = timedelta(0)


def now() -> datetime:
    """Серверное время стенда. Его можно «перемотать» вперёд — на экране и в тестах."""
    return datetime.now(timezone.utc) + _shift


def shift_clock(minutes: int) -> None:
    global _shift
    _shift += timedelta(minutes=minutes)


def to_minor(amount: float | int) -> int:
    """Перевод рублей в копейки для точных проверок границ лимита."""
    return int(round(float(amount) * 100))


def from_minor(minor: int) -> int | float:
    if minor % 100 == 0:
        return minor // 100
    return round(minor / 100.0, 2)


def find_account_by_ext(company_id: str, employee_ext_id: str) -> dict | None:
    for acc in CORPORATE_ACCOUNTS.values():
        if acc["company_id"] == company_id and acc["employee_ext_id"] == employee_ext_id:
            return acc
    return None


def account_view(acc: dict) -> dict:
    available_minor = max(0, to_minor(acc["limit"]) - to_minor(acc["used"]) - to_minor(acc["reserved"]))
    age_sec = int((now() - acc["last_hr_sync_at"]).total_seconds())
    return {
        "login": acc["login"],
        "company_id": acc["company_id"],
        "employee_ext_id": acc["employee_ext_id"],
        "hr_status": acc["hr_status"],
        "hr_revision": acc["hr_revision"],
        "tariff_version": acc["tariff_version"],
        "limit": acc["limit"],
        "used": acc["used"],
        "reserved": acc["reserved"],
        "available": from_minor(available_minor),
        "last_hr_sync_at": acc["last_hr_sync_at"].isoformat(timespec="seconds"),
        "hr_age_sec": max(0, age_sec),
    }


def reset() -> None:
    """Вернуть данные и часы в исходное состояние."""
    global _shift
    _shift = timedelta(0)
    USERS.clear()
    USERS.update({user["login"]: user for user in copy.deepcopy(_SEED["users"])})
    CORPORATE_ACCOUNTS.clear()
    for acc in copy.deepcopy(_SEED.get("corporate_accounts") or []):
        acc["last_hr_sync_at"] = now()
        CORPORATE_ACCOUNTS[acc["login"]] = acc
    HR_EVENTS.clear()
    PAYMENTS.clear()
    DIAGNOSTICS.clear()
    ITEMS.clear()
    for item in copy.deepcopy(_SEED["items"]):
        item["created_at"] = now()
        ITEMS[item["id"]] = item


def view(item: dict) -> dict:
    """Объект в том виде, в котором его отдаёт API."""
    out = {**item, "created_at": item["created_at"].isoformat(timespec="seconds")}
    if item.get("scenario") == "corporate-trip" and item["owner"] in CORPORATE_ACCOUNTS:
        acc = CORPORATE_ACCOUNTS[item["owner"]]
        out["hr_status"] = acc["hr_status"]
        out["hr_revision"] = acc["hr_revision"]
        out["account_limit"] = acc["limit"]
        out["account_used"] = acc["used"]
        out["account_reserved"] = acc["reserved"]
        out["account_available"] = from_minor(
            max(0, to_minor(acc["limit"]) - to_minor(acc["used"]) - to_minor(acc["reserved"]))
        )
    return out


reset()
