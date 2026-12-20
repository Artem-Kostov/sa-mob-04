"""Настройки стенда. Все значения читаются из переменных окружения в момент вызова,
поэтому их можно менять без перезапуска (так делают тесты и панель на экране стенда)."""
import os
from pathlib import Path

# Локальный запуск: если рядом лежит файл .env (копия .env.example), берём настройки из него.
_ENV_FILE = Path(__file__).parent.parent / ".env"
if _ENV_FILE.exists():
    for _line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in _line and not _line.strip().startswith("#"):
            _key, _value = _line.split("=", 1)
            os.environ.setdefault(_key.strip(), _value.strip())

FLAG_VALUES = ("off", "pilot", "on")
PARTNER_MODES = ("ok", "slow", "down", "duplicate", "bad_data")


def flag(name: str) -> str:
    """Состояние feature flag: off — выключено, pilot — только пилот, on — всем."""
    default = "on" if name == "FEATURE_SAMPLE" else "off"   # сценарий-образец включён всегда
    value = os.getenv(name, default).lower()
    return value if value in FLAG_VALUES else "off"


def partner_mode() -> str:
    """Режим заглушки внешней системы."""
    value = os.getenv("PARTNER_MODE", "ok").lower()
    return value if value in PARTNER_MODES else "ok"


def partner_latency_ms() -> int:
    """Сколько «отвечает» внешняя система в режиме slow."""
    return int(os.getenv("PARTNER_SLOW_LATENCY_MS", "5000"))


def partner_timeout_ms() -> int:
    """Допустимое время ожидания внешней системы (демо-допущение для показа: 2000 мс)."""
    return int(os.getenv("PARTNER_TIMEOUT_MS", "2000"))


def hr_freshness_min() -> int:
    """Максимальный возраст успешной сверки HR (демо-допущение для показа: 5 мин)."""
    return int(os.getenv("HR_FRESHNESS_MIN", "5"))


def port() -> int:
    return int(os.getenv("PORT", "8000"))
