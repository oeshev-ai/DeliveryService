# HTTP API

> Вынесено из README без изменений. Обзор и быстрый старт — в [README](../README.md).

## HTTP

Префикс `/oms/v1`, модуль `oms_routes.py`. Все четыре обработчика зависят от `require_api_key`. Сессия БД (`get_db_session`) делает `commit` после успешного выхода и `rollback` при исключении.

| Метод и путь | Поведение в коде |
| --- | --- |
| `GET /oms/v1/orders/{order_id}/public` | `OmsRepository.get_public`; нет заказа — 404 |
| `GET /oms/v1/orders/{order_id}` | полный `OrderDTO` через `to_order_dto`; нет заказа — 404 |
| `POST /oms/v1/orders/verify` | `OmsRepository.verify` после `strip().upper()` у номера; несовпадение — `VerifyResponse(ok=False, reason="not_found_or_mismatch")`. С необязательным `owner_order_id` должен совпасть и полный телефон с этим заказом |
| `GET /oms/v1/orders?phone_last4=` | query ровно 4 цифры; `OmsRepository.list_by_last4`. С необязательным `owner_order_id` — только заказы с тем же полным телефоном |

`require_api_key` сравнивает заголовок `X-API-Key` с `Settings.api_key` через `secrets.compare_digest`. Проверка статуса на `GET /oms/v1/cancel-reasons` — в разделе ниже.

`/admin/v1/faq` и `/admin/v1/tickets`: `_require_admin` сравнивает HTTP Basic (`admin_basic_user`, `admin_basic_password`) через `secrets.compare_digest`. Несовпадение — 401, `detail="Unauthorized"`, заголовок `WWW-Authenticate: Basic`.

Префикс `/webapp/v1`:

| Метод и путь | Поведение в коде |
| --- | --- |
| `GET /webapp/v1/orders/{order_id}` | `get_webapp_user`, затем `WebAppBindingStore.can_access` или `OmsRepository.is_owned` (полный телефон тот же, что у привязанных заказов, — так открываются заказы из истории). Нет доступа — 403, текст `Order is not linked to this user. Verify it in the bot first.` Нет заказа — 404. Тело `WebAppOrderView`, координаты из `MockTmsService.tracking_for` |
| `GET /webapp/v1/history` | binding пользователя; без binding — пустой список. Иначе `OmsRepository.list_full_by_last4(binding.phone_last4, limit=12, owner_order_ids=binding.order_ids)` — заказы с тем же полным телефоном, что у привязанных, — и отзывы этого `user_id` |

`get_webapp_user`: при `webapp_dev_bypass` и `app_env` из `{local, test}` и заголовке `X-WebApp-Dev-User` возвращает пользователя с этим id. Иначе обязателен `X-Telegram-Init-Data`; `validate_init_data` при `TelegramInitDataError` даёт 401. Redis в `app.state` отсутствует — 503 `Redis is not configured`.

`create_api_app` также подключает роутеры с префиксами `/oms/v1` (change, cancel, post-delivery, tms), `/faq/v1`, `/crm/v1`, `/admin/v1/faq`, `/admin/v1/tickets`.

