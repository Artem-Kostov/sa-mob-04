"""Журнал аудита: кто, что, с каким объектом и чем закончилось."""
from app import store

LOG: list = []


def log(event: str, login: str, item_id: str, result: str, details: str = "") -> None:
    LOG.append({
        "at": store.now().isoformat(timespec="seconds"),
        "event": event, "user": login, "item": item_id, "result": result, "details": details,
    })


def entries(item_id: str | None = None) -> list:
    return [row for row in LOG if item_id is None or row["item"] == item_id]


def clear() -> None:
    LOG.clear()
