"""Параллельные и повторные изменения заказа через HTTP API на реальном Postgres."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
import pytest
from fakeredis.aioredis import FakeRedis

from delivery_bot.api import create_api_app
from delivery_bot.config import get_settings
from delivery_bot.db.base import Base
from delivery_bot.db.models import OrderItemModel, OrderModel
from delivery_bot.db.session import create_engine, create_session_factory, session_scope
from delivery_bot.dialog.session import DialogSession
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.oms.post_delivery_client import PostDeliveryClient
from delivery_bot.integrations.oms.schemas import OrderDTO
from delivery_bot.services.review import ReviewService


@pytest.fixture
async def api() -> AsyncIterator[httpx.AsyncClient]:
    """API с чистой схемой, оплаченным и доставленным заказами."""
    get_settings.cache_clear()
    settings = get_settings()
    engine = create_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = create_session_factory(engine)
    async with session_scope(factory) as session:
        for order_id, status in (("ORD-3001", "paid"), ("ORD-3002", "delivered")):
            session.add(
                OrderModel(
                    id=order_id,
                    phone="+79001234567",
                    status=status,
                    address="Москва, ул. Арбат, 1",
                    total_amount=Decimal("900.00"),
                    items=[
                        OrderItemModel(name="Пицца", quantity=1, price=Decimal("600.00")),
                        OrderItemModel(name="Сок", quantity=1, price=Decimal("300.00")),
                    ],
                )
            )
    redis = FakeRedis(decode_responses=True)
    app = create_api_app(enable_lifespan=False)
    app.state.session_factory = factory
    app.state.redis = redis
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": settings.api_key},
    ) as client:
        yield client
    await redis.aclose()
    await engine.dispose()


async def test_parallel_cancel_refunds_once(api: httpx.AsyncClient) -> None:
    """Разные ключи идемпотентности, один заказ → один возврат."""

    async def _cancel(key: str) -> bool:
        resp = await api.post(
            "/oms/v1/orders/cancel",
            json={"order_id": "ORD-3001", "reason_code": "other", "idempotency_key": key},
        )
        return bool(resp.json()["ok"])

    results = await asyncio.gather(*(_cancel(f"parallel-{i}") for i in range(4)))
    assert results.count(True) == 1


async def test_parallel_partial_cancel_refunds_item_once(api: httpx.AsyncClient) -> None:
    """Одна и та же позиция не возвращается дважды."""
    order = (await api.get("/oms/v1/orders/ORD-3001")).json()
    item_id = order["items"][0]["id"]

    async def _cancel(key: str) -> bool:
        resp = await api.post(
            "/oms/v1/orders/partial-cancel",
            json={
                "order_id": "ORD-3001",
                "item_ids": [item_id],
                "reason_code": "other",
                "idempotency_key": key,
            },
        )
        return bool(resp.json()["ok"])

    results = await asyncio.gather(*(_cancel(f"partial-{i}") for i in range(3)))
    assert results.count(True) == 1


async def test_change_address_retry_adds_surcharge_once(api: httpx.AsyncClient) -> None:
    """Повтор с тем же ключом не прибавляет доплату второй раз."""
    body = {
        "order_id": "ORD-3001",
        "address": "Химки, ул. Ленина 1",
        "idempotency_key": "address-key-1",
    }
    first = (await api.post("/oms/v1/orders/change-address", json=body)).json()
    second = (await api.post("/oms/v1/orders/change-address", json=body)).json()
    assert first["ok"] and second["ok"]
    assert first["payment_id"] == second["payment_id"]
    assert Decimal(second["order"]["total_amount"]) == Decimal("1150.00")


async def test_parallel_reorder_same_key_creates_one_order(api: httpx.AsyncClient) -> None:
    """Один ключ → один новый заказ, другой ключ → следующий."""

    async def _reorder(key: str) -> str:
        resp = await api.post(
            "/oms/v1/orders/reorder",
            json={"source_order_id": "ORD-3002", "user_id": "1", "idempotency_key": key},
        )
        return str(resp.json()["order"]["id"])

    same = await asyncio.gather(*(_reorder("reorder-key-1") for _ in range(3)))
    assert set(same) == {"ORD-3003"}
    assert await _reorder("reorder-key-2") == "ORD-3004"


async def test_cancel_message_escapes_comment(api: httpx.AsyncClient) -> None:
    """Текст ответа — HTML для Telegram, комментарий клиента в нём экранирован."""
    resp = await api.post(
        "/oms/v1/orders/cancel",
        json={
            "order_id": "ORD-3001",
            "reason_code": "other",
            "comment": "цена < 500",
            "idempotency_key": "escape-key-1",
        },
    )
    assert "цена &lt; 500" in resp.json()["message"]


async def test_review_can_be_left_after_skip(api: httpx.AsyncClient) -> None:
    """«Пропустить» → напоминание → отзыв сохраняется; второй раз — уже нет."""
    base = {"order_id": "ORD-3002", "channel": "telegram", "user_id": "1"}
    assert (await api.post("/oms/v1/reviews/skip", json=base)).json()["ok"]

    post = PostDeliveryClient("http://test", "key")
    post._client = api
    cache = AsyncMock(spec=OrderStatusCache)
    cache.get.return_value = OrderDTO.model_validate(
        (await api.get("/oms/v1/orders/ORD-3002")).json()
    )
    service = ReviewService(AsyncMock(spec=OmsClient), post, cache)
    session = DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        context={"verified_order_id": "ORD-3002"},
    )
    assert await service.offer_for_order(session, "ORD-3002") is None
    assert "Оцените заказ" in (await service.handle_callback(session, "review:start")).text
    await service.handle_callback(session, "review:rate:5")
    assert "Спасибо" in (await service.handle_input(session, "Отлично")).text
    assert "уже был оставлен" in (await service.handle_callback(session, "review:start")).text


async def test_order_numbers_grow_past_four_digits(api: httpx.AsyncClient) -> None:
    """После ORD-9999 идут ORD-10000, ORD-10001; параллельные номера не совпадают."""
    engine = create_engine(get_settings())
    async with session_scope(create_session_factory(engine)) as session:
        for order_id in ("ORD-9999", "ORD-TEST"):
            session.add(
                OrderModel(
                    id=order_id,
                    phone="+79001234567",
                    status="cancelled",
                    address="Москва",
                    total_amount=Decimal("100.00"),
                    items=[OrderItemModel(name="Сок", quantity=1, price=Decimal("100.00"))],
                )
            )
    await engine.dispose()

    async def _reorder(source: str) -> str:
        resp = await api.post(
            "/oms/v1/orders/reorder",
            json={"source_order_id": source, "user_id": "1", "idempotency_key": "number-key"},
        )
        return str(resp.json()["order"]["id"])

    created = await asyncio.gather(*(_reorder(s) for s in ("ORD-3002", "ORD-9999", "ORD-TEST")))
    assert set(created) == {"ORD-10000", "ORD-10001", "ORD-10002"}
