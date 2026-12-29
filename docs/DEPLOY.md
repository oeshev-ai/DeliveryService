# Запуск и деплой

> Вынесено из README без изменений. Обзор и быстрый старт — в [README](../README.md).

## Запуск

```bash
cp .env.example .env
# COMPOSE_PROJECT_NAME=delivery — имя проекта в комментарии compose
docker compose up -d --build
```

`docker-compose.yml` задаёт `name: delivery`. Сервисы `postgres` (`postgres:16-alpine`) и `redis` (`redis:7-alpine`) без секции `ports`. API публикует `${HOST_API_PORT:-18000}:8000`, health бота — `${HOST_BOT_HEALTH_PORT:-18081}:8081`.

| Сервис | Команда | Зависимости |
| --- | --- | --- |
| `api` | `python scripts/stamp_legacy_db.py`, затем `alembic upgrade head` и uvicorn на `0.0.0.0:8000` | postgres и redis `service_healthy`; healthcheck `GET /ready` |
| `bot` | `python -m delivery_bot` | postgres, redis и api `service_healthy`; `OMS_BASE_URL=http://api:8000`; healthcheck `GET http://localhost:8081/health` |
| `worker` | `python -m delivery_bot.worker` | redis `service_healthy` |

Образ (`Dockerfile`): `python:3.12-slim`, `PYTHONPATH=/app/src`, пользователь `app` (uid/gid 10001), `pip install .`, каталог `webapp` копируется в образ. CMD по умолчанию — uvicorn на порту 8000; compose его переопределяет. `.dockerignore` содержит отдельные токены `.env`, `.venv` и `tests` (`tests/test_alembic_tooling.py`, `test_dockerignore_excludes_secrets_venv_and_tests`).

Redis хранит согласия на ПДн, сессии, ключи идемпотентности и очередь напоминаний. Данные лежат в томе `delivery_redis_data`; снимок пишется раз в минуту при изменениях и при штатной остановке, поэтому после аварии может потеряться до минуты записей.

Обновление со старой версии compose (том Redis был безымянным): без переноса Redis стартует пустым. Один раз выполните до `docker compose up -d --build`:

```bash
docker compose stop api bot worker
docker compose exec redis redis-cli save
docker compose cp redis:/data/dump.rdb ./dump.rdb
docker compose up --no-start redis
docker compose cp ./dump.rdb redis:/data/dump.rdb
docker compose start redis
rm dump.rdb
```

Локальные проверки (как в `.github/workflows/ci.yml`, Python 3.12):

```bash
pip install -e ".[dev]"
ruff check src tests scripts
ruff format --check src tests scripts
mypy
pytest
```

`tests/test_history_queries.py`, `tests/test_review_concurrency.py` и `tests/test_escalation.py` открывают движок по `Settings.database_url`. В CI для этого поднят `postgres:16` и задан `DATABASE_URL=postgresql+asyncpg://delivery:delivery_secret@localhost:5432/delivery`, `APP_ENV=test`. Тесты Redis в `tests/test_session_limits.py`, `tests/test_session_lock.py` и `tests/test_payment_idempotency.py` используют `fakeredis` (dev-зависимость `fakeredis[lua]`).


## Процессы

Бот (`src/delivery_bot/bot_app.py`) поднимает health-сервер aiohttp (`start_health_server`) и вешает `DialogSessionMiddleware` на `dp.update`. Лимитер попыток создаётся из `Settings.verify_max_attempts`, `verify_attempt_window_seconds`, `verify_block_seconds`. Клиенты OMS, post-delivery, FAQ и CRM ходят на `Settings.oms_base_url` с `Settings.api_key`. Трекинг в процессе бота — `MockTmsService`.

API (`create_api_app` в `src/delivery_bot/api/__init__.py`) в lifespan вызывает `seed_orders` (в production — только при `SEED_DEMO_ORDERS=true`, это нужно демо-стенду) и `seed_faq`, кладёт в `app.state` движок, фабрику сессий и Redis. Статика Mini App монтируется на `/ui`, если каталог `webapp/static` существует. Документация FastAPI: `/docs`, `/redoc`.

`GET /health` API без lifespan отвечает 200 и `service=api` (`tests/test_health.py`, `test_api_health_ok`). У бота `GET /health` отвечает 200 и `service=bot`; `GET /ready` без Redis — 503 и `checks.redis=false`, с Redis, отвечающим на ping, — 200 и `checks.redis=true` (`test_bot_health_ok`, `test_bot_ready_without_redis_not_ready`, `test_bot_ready_with_redis_ok`).

Воркер (`WorkerSettings` в `src/delivery_bot/worker/__init__.py`): функции `heartbeat`, `process_review_reminders`, `process_operator_replies`. Cron: heartbeat в минуты 0 и 30, напоминания об отзыве каждые 5 минут, доставка ответов оператора каждые 2 минуты (в том числе по тикетам, закрытым не больше суток назад). Очередь напоминаний — Redis sorted set `review:reminder:queue`; заказ отправленного напоминания хранится в `review:reminder:message:{user_id}:{message_id}` 30 дней, поэтому его кнопки действуют именно на этот заказ.

`ViberAdapter`, `WhatsAppAdapter` и `WebWidgetAdapter`: `is_ready()` возвращает `False` (`tests/test_health.py`, `test_stub_channels_not_ready`).

