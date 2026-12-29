# Конфигурация

> Вынесено из README без изменений. Обзор и быстрый старт — в [README](../README.md).

## Конфигурация

`Settings` (`src/delivery_bot/config.py`) читает окружение и файл `.env`. Имена ниже — переменные окружения этих полей. Значения — умолчания в коде.

| Переменная | Умолчание |
| --- | --- |
| `APP_ENV` | `local` |
| `APP_NAME` | `delivery-bot` |
| `LOG_LEVEL` | `INFO` |
| `LOG_JSON` | `true` |
| `TELEGRAM_BOT_TOKEN` | пустая строка |
| `TELEGRAM_WEBAPP_URL` | `http://localhost:8000/ui` |
| `DATABASE_URL` | `postgresql+asyncpg://delivery:delivery_secret@localhost:5432/delivery` |
| `REDIS_URL` | `redis://localhost:6379/0` |
| `API_KEY` | `dev_api_key_change_me` |
| `ADMIN_BASIC_USER` / `ADMIN_BASIC_PASSWORD` | `admin` / `admin_change_me` |
| `HEALTH_HOST` / `HEALTH_PORT` | `0.0.0.0` / `8081` |
| `SESSION_TTL_SECONDS` | `1800` |
| `CONSENT_TTL_SECONDS` | `31536000` |
| `VERIFY_MAX_ATTEMPTS` | `5` |
| `VERIFY_ATTEMPT_WINDOW_SECONDS` | `900` |
| `VERIFY_BLOCK_SECONDS` | `1800` |
| `OMS_BASE_URL` | `http://localhost:8000` |
| `OMS_TIMEOUT_SECONDS` | `3.0` |
| `STATUS_CACHE_TTL_SECONDS` | `90` |
| `WEBAPP_DEV_BYPASS` | `true` |
| `WEBAPP_BINDING_TTL_SECONDS` | `86400` |
| `WEBAPP_INIT_DATA_MAX_AGE_SECONDS` | `86400` |
| `LLM_FAQ_ENABLED` | `false` |
| `SEED_DEMO_ORDERS` | не задано: `true` вне production, `false` в production |
| `YANDEX_MAPS_API_KEY` | пустая строка |
| `LLM_API_KEY` | пустая строка |
| `LLM_BASE_URL` | `https://api.openai.com/v1` |
| `LLM_MODEL` | `gpt-4o-mini` |
| `LLM_MOCK_LATENCY_MS` | `80` |
| `CLAIM_WINDOW_DAYS` | `14` |
| `REVIEW_REMINDER_DELAY_SECONDS` | `3600` |
| `METRICS_ENABLED` | `true` |

`HOST_API_PORT`, `HOST_BOT_HEALTH_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` читает compose, не `Settings`. В compose `DATABASE_URL` и `REDIS_URL` указывают на хосты `postgres` и `redis`; у бота `TELEGRAM_WEBAPP_URL` по умолчанию `http://localhost:18000/ui`.

`CLAIM_WINDOW_DAYS` читают и API (проверка срока), и бот (текст в сценарии претензии). Адрес и порт API задаёт команда запуска `uvicorn`.

Платежи и трекинг пока только имитируются, настройки для этого нет: `cancel_routes` и `change_routes` создают `MockPaymentGateway`. `bot_app` создаёт `MockTmsService`.

`APP_ENV` принимает только `local`, `test` и `production`; регистр и пробелы по краям не важны. С любым другим значением, например `prod`, `Settings` не создаётся и сервис не стартует.

При `APP_ENV=production` валидатор `Settings._reject_insecure_production` описан в разделе ниже.

`GET /metrics` API отдаёт тело `render_metrics()`. Пустое тело — ответ 404 с текстом `metrics disabled`.

