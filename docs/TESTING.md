# Тесты

> Что покрыто и как запустить. Обзор — в [README](../README.md), инварианты — в [ARCHITECTURE.md](ARCHITECTURE.md).

## Запуск

```bash
pip install -e ".[dev]"
ruff check src tests scripts
ruff format --check src tests scripts
mypy
pytest
```

Три теста открывают реальный Postgres: `test_history_queries.py`, `test_review_concurrency.py`, `test_escalation.py`. Поднять базу и задать окружение:

```bash
docker run -d --name delivery-pg -p 5432:5432 \
  -e POSTGRES_USER=delivery -e POSTGRES_PASSWORD=delivery_secret -e POSTGRES_DB=delivery \
  postgres:16

export DATABASE_URL=postgresql+asyncpg://delivery:delivery_secret@localhost:5432/delivery
export APP_ENV=test
pytest
```

В CI тот же набор на Python 3.12 с сервисом `postgres:16`. Redis поднимать не нужно: тесты Redis идут на `fakeredis[lua]` (dev-зависимость) — Lua-скрипты исполняются по-настоящему.

## Что проверяется

### Деньги и конкурентность

| Тест | Инвариант |
| --- | --- |
| `test_payment_idempotency.py` | Один ключ + одна сумма при двух параллельных вызовах → один `payment_id`, `ok=True`. Тот же ключ с другой суммой → `ok=False`. Разные ключи → разные платежи |
| `test_review_concurrency.py` | Два параллельных `submit_review` на пару `order_id`+`user_id` оставляют одну строку: работает `uq_reviews_order_user`, а не проверка «сначала прочитать» |
| `test_session_lock.py` | Лок освобождается только при совпадении токена; второй обработчик видит состояние, сохранённое первым |
| `test_session_limits.py` | `AttemptLimiter.hit` пропускает `max_attempts - 1` попыток, затем ставит блок и удаляет счётчик; `reset` снова разрешает попытки |

### Данные и запросы

| Тест | Инвариант |
| --- | --- |
| `test_history_queries.py` | Заказ с телефоном `+7 (900) 123-45-67` находится по `4567` при 104 более новых строках с другим телефоном: `LIMIT` применяется после фильтра по `phone_last4`. История из пяти заказов — не больше трёх SQL |
| `test_alembic_tooling.py` | `set_sqlalchemy_url` сохраняет пароль `p%40ss` без потери; `stamp_legacy_db.main` завершает свой `asyncio.run` до вызова `alembic stamp` |
| `test_escalation.py` | Сценарий эскалации и доставка ответов оператора |

### Доступ и конфигурация

| Тест | Инвариант |
| --- | --- |
| `test_health.py` | `/health` API отвечает без lifespan; `/ready` бота без Redis — 503 и `checks.redis=false`; заглушки Viber/WhatsApp/WebWidget не готовы |
| Авторизация OMS | Неверный `X-API-Key` → 401 `Invalid API key`; сравнение через `secrets.compare_digest` |
| Mini App | Верная HMAC-подпись `initData` возвращает id, испорченный hash → `TelegramInitDataError`; `can_access` пускает только к привязанному заказу; `is_telegram_webapp_url` требует https |
| Production-конфиг | Дефолтные секреты, пустой токен и `webapp_dev_bypass=True` при `APP_ENV=production` → `ValidationError: Insecure production configuration` |
| `.dockerignore` | `test_dockerignore_excludes_secrets_venv_and_tests`: токены, `.venv` и `tests` не попадают в образ |

## Правила для новых тестов

- Гонка проверяется **параллельными вызовами**, а не последовательными: идемпотентность и уникальность имеют смысл только под конкуренцией.
- Redis — `fakeredis[lua]`, БД — реальный Postgres. Мокировать SQL нельзя: индексы и `LIMIT` проверяются именно на движке.
- `APP_ENV=test` включает dev-bypass Mini App. Тесты на боевую авторизацию должны явно его выключать.
- Тесты не ходят во внешние системы: OMS поднимается своим API, TMS и платежи — моки с контрактами.