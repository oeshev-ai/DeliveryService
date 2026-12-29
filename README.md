# Delivery Service — бот поддержки доставки с Mini App

> Клиент спрашивает «где мой заказ?» — бот отвечает сам: статус, трекинг курьера на карте, претензия, отзыв, эскалация на оператора.

[![CI](https://github.com/oeshev-ai/DeliveryService/actions/workflows/ci.yml/badge.svg)](https://github.com/oeshev-ai/DeliveryService/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)
![License](https://img.shields.io/badge/license-MIT-green)

**Демо:** [ServizioDiConsegna_bot](https://t.me/ServizioDiConsegna_bot) · демо-заказ `ORD-1001`, последние 4 телефона `4567`
(сценарий: статус → трекинг в Mini App → претензия/возврат → отзыв)
· **API стенда:** `/docs` только внутри стенда, наружу не публикуется
· **Скриншоты:** [docs/screenshots](docs/screenshots)

![трекинг](docs/screenshots/miniapp.gif)

## Задача

«Где мой заказ?» — самый частый вопрос поддержки: оператор ищет статус в трёх системах. Возврат при повторном клике рискует уйти дважды, а форма верификации перебором подбирает чужие заказы.

## Решение

- **Верификация заказа** по номеру и последним 4 цифрам телефона, дальше — статус, состав, адрес и курьер.
- **Mini App трекинга**: карта и позиция курьера внутри Telegram, доступ только после привязки заказа к пользователю.
- **Пост-доставка**: претензии в окне 14 дней (`CLAIM_WINDOW_DAYS`), отзывы, напоминания, эскалация на оператора с доставкой ответов обратно в чат.
- **FAQ и справочники** через HTTP API, админ-эндпоинты под Basic-авторизацией.
- **Три процесса**: бот, API и воркер с cron-задачами (напоминания об отзыве, доставка ответов оператора).

## Результат

- Статус заказа клиент получает без оператора, поддержка разгружена от типовых обращений.
- Повторное нажатие «вернуть деньги» не создаёт второй платёж — идемпотентность на уровне логики, а не интерфейса.
- Перебор номеров заблокирован после 5 попыток, апдейты одного пользователя обрабатываются строго по очереди.
- История из 5 заказов собирается не более чем за 3 SQL-запроса.

## Чем отличается инженерно

- **Идемпотентный возврат.** Один ключ + одна сумма → один `payment_id`; тот же ключ с другой суммой отклоняется. Проверено тестом на параллельных вызовах.
- **Lua-лимитер и лок сессии.** Счётчик попыток и освобождение лока атомарны; чужой токен лок не снимает.
- **Безопасный Mini App.** HMAC-валидация `initData`, TTL привязки, отказ 403 на чужой заказ; dev-bypass работает только в `local`/`test`.
- **Fail-fast конфиг.** В `production` дефолтные секреты и пустой токен поднимают `ValidationError`, а не запускают стенд «как есть».
- **Данные под нагрузкой.** `phone_last4` — хранимая колонка с индексом, `LIMIT` применяется после фильтра; ограничение «один отзыв на заказ+пользователя» на уровне БД.
- **Тесты на реальном Postgres** в CI, Redis — на `fakeredis[lua]`; контейнер работает под uid 10001.

## Быстрый старт

```bash
cp .env.example .env
docker compose up -d --build
```

API — `http://localhost:18000/docs`, Mini App — `/ui`, health бота — `http://localhost:18081/health`.
Локально: `pip install -e ".[dev]"`, затем `python -m delivery_bot`, `uvicorn delivery_bot.api.app:app`, `python -m delivery_bot.worker`.

## Как устроен

```
src/delivery_bot/
  bot_app.py       процесс бота, health-сервер, middleware сессии
  api/             FastAPI: /oms/v1, /webapp/v1, /faq/v1, /crm/v1, /admin/v1
  dialog/          сценарии, лимиты попыток
  integrations/    OMS, платежи, TMS
  db/              модели, репозитории, Alembic
  worker/          cron: напоминания, ответы оператора
webapp/static/     Mini App трекинга
```

Бот ходит в OMS по HTTP с API-ключом, а не в базу напрямую. Трекинг курьера и платёжный шлюз — моки с контрактами (`MockTmsService`, `MockPaymentGateway`): реальные системы подключаются адаптерами без переписывания сценариев.

## Документация

| Файл | Содержание |
| --- | --- |
| [docs/API.md](docs/API.md) | Эндпоинты, авторизация, коды ошибок, примеры curl |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Идемпотентность, Lua-скрипты, лок сессии, разбор конкурентных сценариев |
| [docs/DATA.md](docs/DATA.md) | Таблицы, ревизии Alembic, seed-данные, статусы заказа |
| [docs/CONFIG.md](docs/CONFIG.md) | Все переменные `Settings` и значения по умолчанию |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Compose, Dockerfile, порты, health-проверки |
| [docs/TESTING.md](docs/TESTING.md) | Что покрыто тестами и как их запускать |

## Тесты и CI

```bash
pip install -e ".[dev]"
ruff check src tests scripts && ruff format --check src tests scripts
mypy && pytest
```

CI поднимает `postgres:16` и гоняет тот же набор на Python 3.12.

## Ограничения

- Трекинг и платежи — моки; интеграция с боевыми OMS/TMS/эквайрингом делается адаптерами.
- Каналы Viber/WhatsApp/WebWidget — заглушки, `is_ready()` возвращает `False`.
- LLM-FAQ выключен по умолчанию (`LLM_FAQ_ENABLED=false`).

## Контакт

Telegram: [@OEShevchenko](https://t.me/OEShevchenko) · Email: oeshevip@yandex.ru