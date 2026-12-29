"""Кнопки напоминания об отзыве действуют на заказ из напоминания."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fakeredis.aioredis import FakeRedis

from delivery_bot import worker
from delivery_bot.config import Settings, get_settings
from delivery_bot.db.base import Base
from delivery_bot.db.session import create_engine, create_session_factory
from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.handlers.dialog import on_review_callback
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.oms.post_delivery_client import PostDeliveryClient
from delivery_bot.integrations.oms.post_delivery_schemas import (
    ReviewDTO,
    ReviewResponse,
    ReviewStatusResponse,
)
from delivery_bot.services.review import ReviewService


@pytest.mark.parametrize(
    ("state", "context"),
    [
        (DialogState.SESSION_EXPIRED, {}),
        (DialogState.ORDER_STATUS, {"verified_order_id": "ORD-1001", "phone_last4": "4567"}),
    ],
)
async def test_reminder_button_opens_its_own_order(
    monkeypatch: pytest.MonkeyPatch,
    state: DialogState,
    context: dict[str, str],
) -> None:
    get_settings.cache_clear()
    engine = create_engine(get_settings())
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    redis = FakeRedis(decode_responses=True)
    await redis.zadd("review:reminder:queue", {"telegram:1:ORD-1004": 1})
    bot = MagicMock(
        send_message=AsyncMock(return_value=SimpleNamespace(message_id=77)),
        session=AsyncMock(),
    )
    monkeypatch.setattr(worker, "Bot", MagicMock(return_value=bot))
    await worker.process_review_reminders(
        {
            "settings": Settings(telegram_bot_token="1:test"),
            "redis": redis,
            "session_factory": create_session_factory(engine),
        }
    )
    await engine.dispose()

    post = AsyncMock(spec=PostDeliveryClient)
    post.review_status.return_value = ReviewStatusResponse(
        order_id="ORD-1004",
        can_review=False,
        already_submitted=True,
        review=ReviewDTO(id=1, order_id="ORD-1004", rating=None, comment=None, skipped=True),
    )
    post.submit_review.return_value = ReviewResponse(ok=True, message="Спасибо")
    service = ReviewService(AsyncMock(spec=OmsClient), post, AsyncMock(spec=OrderStatusCache))
    session = DialogSession(
        channel="telegram", user_id="1", consent_accepted=True, state=state, context=dict(context)
    )
    query = AsyncMock()
    query.data = "review:start"
    query.message.message_id = 77
    await on_review_callback(query, session, service, redis)

    assert "ORD-1004" in query.message.answer.await_args.args[0]
    assert session.state == DialogState.REVIEW
    await service.handle_callback(session, "review:rate:5")
    await service.handle_input(session, "Отлично")
    assert post.submit_review.await_args.args[0].order_id == "ORD-1004"
    assert session.context.get("verified_order_id") == context.get("verified_order_id")
    await redis.aclose()
