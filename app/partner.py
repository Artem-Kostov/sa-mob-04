"""Заглушка внешней системы: внешние сервисы (HR-система компании, тарифный контур, биллинг).
Режим задаётся настройкой PARTNER_MODE: ok, slow, down, duplicate, bad_data.
Заглушка не ждёт по-настоящему: время ответа только считается, чтобы тесты были быстрыми."""
from app import config


class PartnerError(Exception):
    def __init__(self, message: str, code: str = "PARTNER_DOWN", duration_ms: int = 0):
        super().__init__(message)
        self.code = code
        self.duration_ms = duration_ms


def timeout_ms() -> int:
    """Сколько мы готовы ждать ответа внешней системы (читается из PARTNER_TIMEOUT_MS)."""
    return config.partner_timeout_ms()


def call(operation: str, item: dict) -> dict:
    mode = config.partner_mode()
    if mode == "down":
        raise PartnerError("внешняя система недоступна", code="PARTNER_DOWN", duration_ms=50)
    waited = 50
    if mode == "slow":
        waited = config.partner_latency_ms()
        if waited > timeout_ms():
            err_code = "HR_TIMEOUT" if operation.startswith("company.") else "PARTNER_TIMEOUT"
            raise PartnerError(
                f"внешняя система не ответила за {timeout_ms()} мс",
                code=err_code,
                duration_ms=waited,
            )
    return {
        "operation": operation,
        "waited_ms": waited,
        "deliveries": 2 if mode == "duplicate" else 1,   # duplicate: событие пришло дважды
        "suspicious": mode == "bad_data",                # bad_data: данные устарели или некорректны
    }
