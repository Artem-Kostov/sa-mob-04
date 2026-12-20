"""Бизнес-правила сценариев (guard-функции).

Правило получает объект и пользователя и возвращает пару: (разрешено ли действие, причина отказа).
Правило подключается к действию в файле сценария строкой  guard: имя_функции."""
from datetime import timedelta

from app import config, store


def within_limit(item: dict, user: dict):
    """Образец 1. Числовое ограничение: действие разрешено, пока не исчерпан лимит."""
    if item.get("used", 0) >= item.get("limit", 1):
        return False, "лимит исчерпан"
    return True, ""


def fresh_enough(item: dict, user: dict):
    """Образец 2. Ограничение по времени: не позже fresh_min минут после создания объекта.
    Время берётся с сервера (store.now), а не с устройства пользователя."""
    deadline = item["created_at"] + timedelta(minutes=item.get("fresh_min", 60))
    if store.now() > deadline:
        return False, "прошло слишком много времени"
    return True, ""


def _check_hr_binding_and_freshness(item: dict):
    acc = store.CORPORATE_ACCOUNTS.get(item["owner"])
    if not acc:
        return None, "Корпоративная привязка не найдена. Оплата компанией недоступна"
    if acc.get("hr_revision") is None:
        return None, "Неизвестна версия кадрового статуса. Требуется сверка с HR"
    if acc.get("hr_status") != "active":
        return None, "Поездка отклонена: сотрудник уволен, оплата компанией недоступна"
    max_age = timedelta(minutes=config.hr_freshness_min())
    if store.now() - acc["last_hr_sync_at"] > max_age:
        return None, "Не удалось проверить оплату компанией: кадровые данные устарели. Повторите позже"
    return acc, ""


def corporate_policy_allowed(item: dict, user: dict):
    """MOB-04 (FR-01, FR-03, FR-07): проверка активного статуса HR, свежести сверки и лимита."""
    acc, err = _check_hr_binding_and_freshness(item)
    if err:
        return False, err
    cost_minor = store.to_minor(item.get("cost", 0))
    if cost_minor <= 0:
        return False, "Некорректная стоимость поездки"
    avail_minor = store.to_minor(acc["limit"]) - store.to_minor(acc["used"]) - store.to_minor(acc["reserved"])
    if cost_minor > avail_minor:
        return False, "Недостаточно корпоративного лимита"
    return True, ""


def corporate_start_allowed(item: dict, user: dict):
    """MOB-04 (FR-01, FR-03): повторная проверка статуса HR, свежести данных и резерва перед стартом."""
    acc, err = _check_hr_binding_and_freshness(item)
    if err:
        return False, err
    if store.to_minor(item.get("reserved", 0)) < store.to_minor(item.get("cost", 0)):
        return False, "Нет подтверждённого резерва корпоративного лимита"
    return True, ""


def corporate_payment_allowed(item: dict, user: dict):
    """MOB-04 (NFR-03): запрет повторной оплаты уже оплаченной поездки."""
    if item.get("payment_status") == "paid":
        return False, "Поездка уже оплачена"
    return True, ""
