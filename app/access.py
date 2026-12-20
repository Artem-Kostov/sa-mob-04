"""Проверки доступа. Право решает сервер: то, что кнопка скрыта на экране, защитой не считается."""
from app import store

SERVICE_ROLES = set(store.DOMAIN["service_roles"])   # роли, которым по работе нужен чужой объект


class AccessDenied(Exception):
    pass


def current_user(login: str | None) -> dict:
    """Учебное упрощение: пользователь определяется заголовком X-Demo-User, без пароля."""
    if not login or login not in store.USERS:
        raise AccessDenied("неизвестный пользователь: выберите пользователя стенда")
    return store.USERS[login]


def require_role(user: dict, roles) -> None:
    if not set(user["roles"]) & set(roles):
        raise AccessDenied("недостаточно прав")


def require_owner(user: dict, item: dict) -> None:
    """Объект доступен владельцу и служебным ролям."""
    if item["owner"] != user["login"] and not set(user["roles"]) & SERVICE_ROLES:
        raise AccessDenied("это чужой объект")
