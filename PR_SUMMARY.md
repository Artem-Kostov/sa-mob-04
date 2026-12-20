# Pull Request — ОМ3 (MOB-04)

Опубликовано в ветке `om3-handoff` ([Pull Request № 1](https://github.com/Artem-Kostov/sa-mob-04/pull/1)). Проверки выполняются локально и в GitHub Actions (`Проверки` и `Документация`).

## Что сделано

Доработан сценарий `corporate-trip` (кейс **MOB-04 · Корпоративные поездки — нестабильные интеграции**): добавлена серверная проверка прав, статуса HR, свежести данных, версий и дублей HR-событий, резерва/лимита, повторной проверки перед стартом, отмены со снятием резерва при увольнении до старта и однократной корпоративной оплаты по ключу операции; вынесен таймаут `PARTNER_TIMEOUT_MS=2000`; заполнены 7 страниц релизного пакета и включён согласованный пакет передачи разработчику со схемами ОМ2.

## Ссылки на проверки

- **Красный прогон (до реализации):** `.venv/bin/python -m pytest -q --tb=short` → `15 failed, 17 passed in 0.11s` (упали `test_my_scenario_audits_denied_action` без `access_denied`, `test_slow_partner_hits_timeout` с зашитым `30000 мс` и 13 тестов `tests/test_my_scenario.py`).
- **Красный прогон QA (отключение `guard:`):** при временном удалении `guard: corporate_policy_allowed` тест `tests/test_my_scenario.py::test_negative` упал с `AssertionError: assert 200 == 422` (`1 failed in 0.04s`).
- **Зелёный прогон:** `.venv/bin/python -m pytest -v` → **`34 passed`**.
- **Паспорт сдачи:** `.venv/bin/python scripts/passport.py` → **12/12 проверок ОМ3 = ✅**.
- Подробности зафиксированы в [docs/03-release/03-tests.md](docs/03-release/03-tests.md) и [docs/03-release/07-journal.md](docs/03-release/07-journal.md).

## Четыре микродоработки (ОМ3)

- [x] DEV: сценарий `scenarios/corporate-trip.yaml` дописан, правила подключены в `app/rules.py`, проверены `off` / `pilot` / `on`
- [x] INFRA: таймаут вынесен в `PARTNER_TIMEOUT_MS` (`app/config.py`, `app/partner.py`), параметры добавлены в `docker-compose.yml` и `.env.example`
- [x] QA: написаны негативный, граничный и сквозные автотесты в `tests/test_my_scenario.py`, тест проверен на падение без `guard:`
- [x] SEC: матрица ролей сверена в `docs/03-release/04-access.md`, включён `test_my_scenario_audits_denied_action`, добавлена запись `access_denied` в `audit`

## Самопроверка перед сдачей (слайд 16)

- [x] Срез MVP узкий и обоснованный? — Да: один путь корпоративной поездки `TR-101` (`MARKED → CONFIRMED → STARTED → COMPLETED / CANCELLED / REVIEW`), B2B-кабинет, T+1 и реальные интеграции вынесены за скоуп ([docs/03-release/01-mvp.md](docs/03-release/01-mvp.md)).
- [x] Каждый критерий приёмки проверяется тестом? — Да: все `AC1–AC6` связаны с `T1–T10` и автотестами ([docs/03-release/02-acceptance.md](docs/03-release/02-acceptance.md), [docs/03-release/03-tests.md](docs/03-release/03-tests.md)).
- [x] Есть условие отключения функции? — Да: перевод `FEATURE_CORPORATE_TRIP=off` при оплате уволенному, двойном списании, деградации `HR_TIMEOUT` или росте `bad_data` ([docs/03-release/05-release-plan.md](docs/03-release/05-release-plan.md)).
- [x] Роли в матрице совпадают с ролями сценария? — Да: `owner`, `system`, `company_admin`, `operator`, `accountant` сверены с `scenarios/corporate-trip.yaml` и `app/main.py` ([docs/03-release/04-access.md](docs/03-release/04-access.md)).
- [x] Названы конкретные ограничения стенда? — Да: хранение в памяти, `X-Demo-User`, имитатор партнёра и HR, один процесс, демо-допущения порогов ([docs/03-release/06-limits.md](docs/03-release/06-limits.md)).
