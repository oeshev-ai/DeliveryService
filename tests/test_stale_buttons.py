"""Кнопки старых сообщений не действуют на другой заказ."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fakeredis.aioredis import FakeRedis

from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.handlers.dialog import on_cancel_callback
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.change_schemas import AddressQuoteResponse
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.oms.schemas import OrderDTO
from delivery_bot.services.order_cancel import OrderCancelService
from delivery_bot.services.order_change import OrderChangeService


async def _cache_with_orders(redis: FakeRedis) -> OrderStatusCache:
    cache = OrderStatusCache(redis, ttl_seconds=60)
    for order_id in ("ORD-A", "ORD-B"):
        await cache.set(
            OrderDTO(
                id=order_id,
                status="paid",
                address="Москва",
                total_amount=Decimal("500"),
                phone_last4="4567",
            )
        )
    return cache


def _session() -> DialogSession:
    return DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=DialogState.MAIN_MENU,
        context={"verified_order_id": "ORD-A", "phone_last4": "4567"},
    )


async def test_cancel_confirm_after_order_switch_is_rejected() -> None:
    redis = FakeRedis(decode_responses=True)
    oms = AsyncMock(spec=OmsClient)
    service = OrderCancelService(oms, await _cache_with_orders(redis))
    session = _session()
    await service.start(session)
    await service.handle_callback(session, "cancel:full")
    await service.handle_callback(session, "cancel:reason:changed_mind")
    await service.handle_callback(session, "cancel:comment_skip")

    session.context["verified_order_id"] = "ORD-B"
    resp = await service.handle_callback(session, "cancel:confirm")

    oms.cancel_order.assert_not_awaited()
    assert "другому заказу" in resp.text
    assert session.state == DialogState.CANCEL_MENU
    await redis.aclose()


async def test_change_buttons_after_order_switch_are_rejected() -> None:
    redis = FakeRedis(decode_responses=True)
    oms = AsyncMock(spec=OmsClient)
    oms.quote_address.return_value = AddressQuoteResponse(
        ok=True,
        in_zone=True,
        surcharge=Decimal("250"),
        message="Доплата",
        normalized_address="Химки, ул. Ленина 1",
        can_change_address=True,
    )
    service = OrderChangeService(oms, await _cache_with_orders(redis))
    session = _session()
    await service.handle_callback(session, "change:address")
    await service.handle_input(session, "Химки, ул. Ленина 1")
    assert session.state == DialogState.CHANGE_CONFIRM_PAY

    session.context["verified_order_id"] = "ORD-B"
    await service.handle_callback(session, "change:pay_confirm")
    await service.handle_callback(session, "change:slot:slot_today_16_18")

    oms.change_address.assert_not_awaited()
    oms.change_slot.assert_not_awaited()
    await redis.aclose()


async def test_older_confirm_message_is_stale() -> None:
    """Два экрана подтверждения в чате: действует только последний."""
    service = AsyncMock(spec=OrderCancelService)
    session = _session()
    session.state = DialogState.CANCEL_CONFIRM
    session.context["confirm_message_id"] = 20
    query = AsyncMock()
    query.data = "cancel:confirm"
    query.message = SimpleNamespace(message_id=10, answer=AsyncMock())

    await on_cancel_callback(query, session, service)

    service.handle_callback.assert_not_awaited()
    query.answer.assert_awaited_once()
