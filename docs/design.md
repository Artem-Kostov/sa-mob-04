# Модель прототипа и схема состояний (MOB-04)

Сохраняем единый корпоративный контур из ОМ2 ([редактируемые схемы ОМ2](https://github.com/Artem-Kostov/sa-mob-04/blob/om3-handoff/materials/README.md)). Интерфейс сотрудника (`app/static/index.html`) обращается к серверу Flask (`app/main.py` + `app/scenario_engine.py` + `app/rules.py`). Имитаторы HR, тарифа и оплаты (`app/partner.py`, `/api/corporate/hr-events`) дают воспроизводимые ответы и **не являются реальными внешними интеграциями**. В целевом прототипе вне учебного стенда данные хранятся в SQLite/PostgreSQL; на текущем стенде используется in-memory хранилище `app/store.py` (сбрасывается при перезапуске и кнопке «Сбросить стенд»).

```mermaid
flowchart LR
    E[Сотрудник rider_a] -->|check_policy, start_trip, complete_trip| A[Сервер стенда Flask]
    D[Администратор company_admin] -->|HR-событие: company_id, event_id, hr_revision, status| A
    A -->|company.policy / company.hr_check / billing.charge| P[Имитатор партнёра app/partner.py]
    A -->|привязки, резервы, заказы, HR_EVENTS, PAYMENTS, AUDIT| S[(Хранилище стенда app/store.py)]
    O[Оператор operator] -->|аудит и диагностика без PII| A
```

## Источники истины и хранимые данные (`FR-07`)

| Данные | Кто определяет | Что хранит стенд |
| --- | --- | --- |
| Статус занятости | HR компании | `CORPORATE_ACCOUNTS`: пара `(company_id, employee_ext_id)`, `hr_status`, `hr_revision`, `last_hr_sync_at` |
| Максимум лимита | Тарифный контур | `tariff_version`, `limit`, `used`, `reserved` (расчёты границ выполняются в копейках через `to_minor`) |
| Итоговый тип и оплата | Платформа мобильности | `ITEMS[id]`: `state`, `reserved`, `actual_cost`, `final_type`, `payment_status`, `operation_key`; журнал `PAYMENTS` |
| Обработанные события HR | Платформа мобильности | `HR_EVENTS[(company_id, event_id)]`: защита от дублей и отката версии |

## Машина состояний (`scenarios/corporate-trip.yaml`)

```mermaid
stateDiagram-v2
    [*] --> MARKED
    MARKED --> CONFIRMED : check_policy (HR active, свежий, лимит >= cost)
    MARKED --> MARKED : check_policy / on_fail (down, timeout)
    MARKED --> REVIEW : check_policy / on_bad_data
    CONFIRMED --> STARTED : start_trip (повторная проверка HR и резерва)
    CONFIRMED --> CONFIRMED : start_trip / on_fail или HR устарел (резерв сохранён)
    CONFIRMED --> REVIEW : start_trip / on_bad_data
    CONFIRMED --> CANCELLED : увольнение HR до старта или cancel_trip (резерв снят)
    STARTED --> COMPLETED : complete_trip (однократная оплата по operation_key)
    STARTED --> STARTED : complete_trip / on_fail (оплата не проведена, резерв сохранён)
    STARTED --> REVIEW : complete_trip / on_bad_data или факт > резерв
    MARKED --> CANCELLED : cancel_trip
    REVIEW --> CANCELLED : cancel_trip (резерв снят)
```

## Ключевые инварианты

1. **Увольнение и гонка со стартом:** явное увольнение (`status=dismissed`) отменяет неначатые поездки (в состоянии `CONFIRMED` или перешедшие в `REVIEW` до старта) и снимает их резерв (`0 ₽`). Поездки, уже перешедшие в `STARTED` (включая `REVIEW` после старта), завершаются по действующим правилам.
2. **Версии и дубликаты HR:** повтор пары `(company_id, event_id)` возвращает `duplicate_ignored` без изменения состояния. Версия `hr_revision <= текущей` возвращает `stale_ignored` (старый `active v7` не перезаписывает `dismissed v8`). Событие без `hr_revision` отклоняется (`422`) и не выдаёт допуск.
3. **Однократная оплата (`NFR-03`):** платёж получает ключ `f"{trip_id}:corporate_charge"`. Даже при `PARTNER_MODE=duplicate` создаётся ровно 1 запись в `PAYMENTS`. При таймауте (`PARTNER_TIMEOUT_MS`), `down`, `bad_data` или `actual_cost > reserved` списание не выполняется.
4. **Приватность (`FR-06`):** маршруты, геоточки и факт личных поездок работодателю, бухгалтерии и в журнал диагностики не передаются.
