---
title: Тестовые сценарии
sidebar_position: 3
---

# Тестовые сценарии и результаты прогонов (MOB-04)

Все 10 проверок покрывают критерии `AC1–AC6` и дополнительно подтверждены автотестами в `tests/test_my_scenario.py`, `tests/test_access.py` и `tests/test_fallback.py`, а также ручной проверкой через HTTP/браузер.

| ID / критерий | Действие | Ожидание | Факт | Способ |
| --- | --- | --- | --- | --- |
| T1 / AC1 (негативный) | `TR-101`, `cost=1500.01` (> остатка 1 500 ₽), `POST /api/scenario/TR-101/check_policy` от `rider_a` | `422`, ошибка про лимит, состояние `MARKED`, резерв `0` | Пройден (`test_negative`) | Автотест |
| T2 / AC1 (граничный) | `TR-101`, `cost=1500` (ровно остаток 1 500 ₽), `POST /api/scenario/TR-101/check_policy` от `rider_a` | `200`, `CONFIRMED`, резерв `1500`, доступно `0` | Пройден (`test_corner_case`) | Автотест |
| T3 / AC2 (сквозной) | `rider_a`: `check_policy` (650 ₽) → `start_trip` → `complete_trip` (620 ₽, `PARTNER_MODE=duplicate`) → повторный `complete_trip` | `COMPLETED`, `paid`, `corporate`, 1 платёж `TR-101:corporate_charge`, `used=1120`, `reserved=0`, `available=880`, повтор `409` | Пройден (`test_full_corporate_trip_happy_path_and_single_payment` + браузер) | Автотест + руками |
| T4 / AC3 (интеграционный) | `TR-101` в `CONFIRMED` → `company_admin` шлёт `dismissed v8`, дубль `v8`, старый `active v7` → `start_trip` | `TR-101` → `CANCELLED`, резерв `0`, статус `dismissed v8`, дубль/старое проигнорированы, старт `409` | Пройден (`test_dismissal_before_start_cancels_and_ignores_dup_and_stale` + браузер) | Автотест + руками |
| T5 / AC3 | `TR-101` в `STARTED` → `company_admin` шлёт `dismissed v9` → `complete_trip` (620 ₽) | Начатая поездка не отменяется и завершается в `COMPLETED` с оплатой | Пройден (`test_dismissal_after_start_allows_completion`) | Автотест |
| T6 / AC4 | `PARTNER_MODE=slow` (`5000 мс > PARTNER_TIMEOUT_MS=2000 мс`) и `down` на `check_policy`, `start_trip`, `complete_trip`; 3 таймаута за 5 мин* | `fallback`, оплата не проведена, резерв на `start_trip`/`complete_trip` сохранён, `alert_active=true`, в диагностике нет PII | Пройден (`test_slow_partner_hits_timeout`, `test_partner_timeout_and_down_block_payment_and_preserve_reserve`, `test_hr_timeout_alert_threshold_and_no_pii`) | Автотест + руками |
| T7 / AC4 | `PARTNER_MODE=bad_data` на `complete_trip`, а также `actual_cost=900 > reserved=650` | `REVIEW`, оплата не разрешена и не списана (`PAYMENTS` пуст) | Пройден (`test_partner_bad_data_blocks_payment_and_sends_to_review`, `test_actual_cost_above_reserve_goes_to_reconciliation_without_charge`) | Автотест |
| T8 / AC4 | Перемотка часов `+6 мин` (> порога свежести 5 мин*): `start_trip` по `CONFIRMED` `TR-101` и `check_policy` по новому `TR-102` | `422`; у `TR-101` сохранены `CONFIRMED` и резерв 650 ₽; у `TR-102` резерв не создан | Пройден (`test_stale_hr_blocks_new_confirm_and_preserves_reserve_on_start` + браузер) | Автотест + руками |
| T9 / AC5 (доступ и аудит) | `test-visitor` вызывает `check_policy` на `TR-101`; `rider_a` вызывает `POST /api/corporate/hr-events`; событие HR без `hr_revision` | `403`, объект и резерв не меняются, в аудите есть `access_denied`; без `hr_revision` — `422` | Пройден (`test_my_scenario_audits_denied_action`, `test_hr_event_access_control_and_audit`, `test_missing_hr_revision_rejected`) | Автотест + руками |
| T10 / AC6 (флаги) | Переключение `FEATURE_CORPORATE_TRIP`: `off`, `pilot`, `on` для `TR-101` и `TR-102` | `off` → `404` всем; `pilot` → только `TR-101`; `on` → оба | Пройден (`test_feature_flag_off_pilot_on` + браузер) | Автотест + руками |

## Красный прогон (локальный, до реализации и при отключении правила)

1. **Исходный красный прогон до доработки кода** (`.venv/bin/python -m pytest -q --tb=short`):
   - Итог: **`15 failed, 17 passed in 0.11s`**.
   - `tests/test_access.py::test_my_scenario_audits_denied_action` — `FAILED`: `assert False` (отсутствует `access_denied` в `audit` файла `scenarios/corporate-trip.yaml`).
   - `tests/test_fallback.py::test_slow_partner_hits_timeout` — `FAILED`: `assert 'done' == 'fallback'` (таймаут был зашит в `app/partner.py` на `30000 мс`).
   - Все 13 тестов `tests/test_my_scenario.py` — `FAILED` (не реализованы роли, правила, переходы и `/api/corporate/hr-events`).
2. **Целевой красный прогон QA (проверка, что тест ловит отключение `guard:`):**
   - Временно закомментирована строка `guard: corporate_policy_allowed` в `scenarios/corporate-trip.yaml`.
   - Команда: `.venv/bin/python -m pytest tests/test_my_scenario.py::test_negative -q --tb=short`
   - Итог: **`1 failed in 0.04s`** — `AssertionError: assert 200 == 422` (поездка на 1500,01 ₽ при лимите 1500 ₽ прошла без отказа). После проверки строка `guard:` возвращена.

## Зелёный прогон (локальный, итоговый)

- Команда: `.venv/bin/python -m pytest -v`
- Итог: **`34 passed`** (0 failed, 0 skipped; включая регрессионные тесты `test_dismissal_cancels_unstarted_review_trip_but_keeps_started_review` и `test_billing_timeout_does_not_trigger_hr_timeout_alert`).
- Проверка паспорта сдачи: `.venv/bin/python scripts/passport.py` — **12 из 12 проверок ОМ3 = ✅**.
- *Статус GitHub Actions:* доработка опубликована в ветке `om3-handoff` ([Pull Request № 1](https://github.com/Artem-Kostov/sa-mob-04/pull/1)); автоматические проверки `Проверки` (тесты, Docker-образ и `/health`, паспорт сдачи) и `Документация` (сборка сайта Docusaurus) запускаются в GitHub Actions.
