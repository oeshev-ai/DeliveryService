"""Окно претензии берётся из настройки CLAIM_WINDOW_DAYS."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from delivery_bot.api import post_delivery_routes
from delivery_bot.config import Settings
from delivery_bot.dialog.session import DialogSession
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.oms.post_delivery_client import PostDeliveryClient
from delivery_bot.integrations.oms.post_delivery_schemas import CreateClaimRequest
from delivery_bot.services.claim import ClaimService


async def test_api_uses_configured_window(monkeypatch: pytest.MonkeyPatch) -> None:
    order = SimpleNamespace(
        id="ORD-1004",
        status="delivered",
        delivered_at=datetime.now(UTC) - timedelta(days=5),
    )
    orders = AsyncMock()
    orders.get_by_id.return_value = order
    monkeypatch.setattr(post_delivery_routes, "OmsRepository", lambda _session: orders)
    body = CreateClaimRequest(
        order_id="ORD-1004",
        channel="telegram",
        user_id="1",
        reason_code=post_delivery_routes.CLAIM_REASONS[0][0],
    )

    result = await post_delivery_routes.create_claim(
        body, None, AsyncMock(), Settings(claim_window_days=3)
    )

    assert result.ok is False
    assert "3 дней" in result.message


async def test_bot_shows_configured_window() -> None:
    cache = AsyncMock(spec=OrderStatusCache)
    cache.get.return_value = SimpleNamespace(id="ORD-1004", status="delivered")
    service = ClaimService(
        AsyncMock(spec=OmsClient), AsyncMock(spec=PostDeliveryClient), cache, window_days=30
    )
    session = DialogSession(
        channel="telegram", user_id="1", context={"verified_order_id": "ORD-1004"}
    )

    assert "30 дней" in (await service.start(session)).text
