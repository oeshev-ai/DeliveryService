# Архитектура

> Вынесено из README без изменений. Обзор и быстрый старт — в [README](../README.md).

## Архитектурные решения

Параллельные вызовы `AttemptLimiter.hit` (`src/delivery_bot/dialog/limits.py`, скрипт `_HIT_LUA`) разрешают ровно `max_attempts - 1` попыток, затем ставят блок и удаляют ключ счётчика. После блока `AttemptLimiter.check` возвращает `allowed=False`. `AttemptLimiter.reset` снова разрешает попытки и обнуляет счётчик.

`DialogSessionMiddleware` (`src/delivery_bot/middleware/__init__.py`) сериализует апдейты одного пользователя: второй обработчик видит состояние, сохранённое первым. `_release_lock` (Lua `_RELEASE_LOCK_LUA`) удаляет ключ лока только при совпадении токена. Если лок не получен, handler не вызывается. `_extract_user_id` читает id из `Update.message.from_user` и из `data["event_from_user"]`.

`RedisSessionStore.get` без записи создаёт сессию в состоянии `AWAITING_CONSENT`. `save` пишет сессию и, при принятом согласии, отдельный ключ согласия; без согласия этот ключ удаляется. «Не принимаю» также очищает контекст сессии и закрывает доступ к Mini App (`WebAppBindingStore.revoke`), а кнопки сценариев до нового согласия отвечают запросом согласия. `clear_session` удаляет сессию; следующая `get` сохраняет `consent_accepted=True` и ставит состояние `SESSION_EXPIRED`.

`MockPaymentGateway.refund` (`src/delivery_bot/integrations/payments/mock.py`, `_idempotent_op`) с одним ключом и одной суммой при двух параллельных вызовах возвращает один `payment_id` и `ok=True`. Тот же ключ с другой суммой возвращает `ok=False`, в `message` есть «другой суммой». Разные ключи дают разные `payment_id`.

`Settings._reject_insecure_production`: при `app_env=local` принимаются `api_key=dev_api_key_change_me`, `admin_basic_password=admin_change_me`, пустой `telegram_bot_token` и `webapp_dev_bypass=True`. При `app_env=production` этот набор поднимает `ValidationError` с текстом `Insecure production configuration`. Набор с другими секретами, непустым токеном и `webapp_dev_bypass=False` создаётся. `APP_ENV` принимает только `local`, `test` и `production`; регистр и пробелы по краям не важны. С любым другим значением, например `prod`, `Settings` не создаётся и сервис не стартует.

`require_api_key` (`src/delivery_bot/api/auth.py`): `GET /oms/v1/cancel-reasons` с неверным `X-API-Key` отвечает 401 и `detail == "Invalid API key"`. Верный ключ из `get_settings().api_key` отвечает 200 и JSON-списком.

`validate_init_data` (`src/delivery_bot/webapp/telegram_auth.py`) с верной HMAC-подписью возвращает `id` пользователя. Строка с испорченным hash поднимает `TelegramInitDataError`. `WebAppBindingStore.grant` (`src/delivery_bot/webapp/bindings.py`) открывает `can_access` этому пользователю на выданный `order_id`; другой `order_id` и другой пользователь получают `False`. `is_telegram_webapp_url` возвращает `True` для `https` с непустым netloc; для `http://localhost:8000/ui` и для `None` возвращает `False`. `_webapp_order_url` кладёт `order_id` в query; с аргументом `tab` добавляет `tab` в query и fragment `#tab=`.

`phone_last4` (`src/delivery_bot/integrations/oms/repository.py`) для `+79001234567` и `900-123-45-67` возвращает `4567`. `OmsRepository.list_full_by_last4` фильтрует равенством по колонке `orders.phone_last4` и применяет `LIMIT` уже к совпадениям: заказ с телефоном `+7 (900) 123-45-67` находится по `4567` при `limit=12`, когда в таблице есть 104 более новые строки с другим телефоном. В этом запросе нет `regexp_replace`. Сборка списка истории вызовами `list_full_by_last4(..., limit=12)` и `PostDeliveryRepository.get_reviews_for_orders` для пяти заказов выполняет не больше трёх SQL-запросов.

`normalize_order_id` превращает `1001` и `ord-1001` в `ORD-1001`; для `abc` возвращает `None`. `OrderStatusService.select_order` при уже лежащих в контексте `phone_last4` и `phone_order_id` (подтверждённый заказ) вызывает `verify` с `owner_order_id`: при совпадении полного телефона состояние остаётся вне `AWAITING_PHONE_LAST4`. При несовпадении или без предыдущей верификации `select_order` переводит сессию в `AWAITING_PHONE_LAST4`. При ответе OMS `ok=False` текст `handle_input` содержит «попыток». В сценарии с публичным статусом «в пути» ввод `1001` ведёт в `AWAITING_PHONE_LAST4`, ввод `4567` записывает `verified_order_id=ORD-1001` и включает в текст имя курьера и адрес.

`ReviewModel` задаёт `UniqueConstraint("order_id", "user_id", name="uq_reviews_order_user")`. Два параллельных `PostDeliveryRepository.submit_review` на одну пару `order_id`+`user_id` оставляют одну строку `reviews`; оба вызова возвращают эту пару. Тест создаёт таблицы через `Base.metadata.create_all`.

`set_sqlalchemy_url` (`src/delivery_bot/db/alembic_url.py`) записывает URL так, что пароль `p%40ss` читается обратно тем же значением. `migrations/env.py` и `scripts/stamp_legacy_db.py` вызывают `set_sqlalchemy_url` и не вызывают `set_main_option("sqlalchemy.url"`. `stamp_legacy_db.main` завершает проверку БД своим `asyncio.run` и только потом вызывает `alembic stamp`; когда подменённый `stamp` сам вызывает `asyncio.run`, `main` возвращает 0.

`MockTmsService.tracking_for` при `status="delivering"` и имени курьера ставит `gps_available=True` и непустые `courier_lat`/`courier_lon`. При `status="paid"` без имени курьера `gps_available=False` и `courier_lat is None`.
