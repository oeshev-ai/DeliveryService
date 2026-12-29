# Данные и миграции

> Вынесено из README без изменений. Обзор и быстрый старт — в [README](../README.md).

## Данные

Начальная ревизия Alembic: `48a5fd403aa1` (`migrations/versions/48a5fd403aa1_initial_schema.py`). `migrations/env.py` берёт URL через `set_sqlalchemy_url(get_settings().database_url)` и гоняет миграции асинхронным движком.

Таблицы ревизии `48a5fd403aa1` (модели в `src/delivery_bot/db/models.py`): `orders`, `order_items`, `faq_articles`, `claims`, `reviews`, `escalation_tickets`, `escalation_messages`. У `reviews` ограничение `uq_reviews_order_user` на `(order_id, user_id)`. Ревизия перед созданием ограничения удаляет дубликаты с меньшим `id`.

Ревизия `e6b1c0a4d2f3` добавляет на `orders` хранимую колонку `phone_last4` (`right(regexp_replace(phone, '[^0-9]', '', 'g'), 4)`) и индекс `ix_orders_phone_last4`.

Ревизия `b7d2f4a81c39` создаёт `idempotent_operations`: ключ операции, заказ-результат и `payment_id`. Строка пишется в одной транзакции с изменением заказа, поэтому повтор смены адреса или повторного заказа с тем же `idempotency_key` возвращает прежний результат и ничего не применяет второй раз.

`seed_orders` запускается при `Settings.demo_orders_enabled` (`SEED_DEMO_ORDERS`; по умолчанию везде, кроме production), добавляет отсутствующие строки и не перезаписывает уже существующий `id`. Телефон `+79001234567` (последние 4 цифры `4567`): `ORD-1001` `delivering`, `ORD-1002` `paid`, `ORD-1004` `delivered`, `ORD-1005` `confirmed`, `ORD-1006` `paid`. Телефон `+79007654321`: `ORD-1003` `assembling`. Для уже лежащего `ORD-1004` в статусе `delivered` без `delivered_at` проставляется момент «сутки назад».

Статусы `OrderStatus`: `created`, `confirmed`, `paid`, `assembling`, `ready`, `handed_to_courier`, `delivering`, `delivered`, `cancelled`.

