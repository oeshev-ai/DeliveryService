"""Брошенный сценарий не перехватывает следующий."""

from unittest.mock import AsyncMock

import pytest

from delivery_bot.dialog.limits import AttemptLimiter
from delivery_bot.dialog.session import DialogSession
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.tms.mock import MockTmsService
from delivery_bot.services.courier import CourierService
from delivery_bot.services.order_change import OrderChangeService
from delivery_bot.services.order_status import OrderStatusService


@pytest.mark.parametrize("action", ["status", "select", "courier"])
async def test_new_scenario_forgets_abandoned_change(action: str) -> None:
    session = DialogSession(channel="telegram", user_id="1", consent_accepted=True)
    oms = AsyncMock(spec=OmsClient)
    cache = AsyncMock(spec=OrderStatusCache)
    await OrderChangeService(oms, cache).start(session)
    assert session.context["after_verify"] == "change"

    status = OrderStatusService(oms, cache, AsyncMock(spec=AttemptLimiter))
    if action == "status":
        await status.start(session)
    elif action == "select":
        await status.select_order(session, "ORD-1001")
    else:
        await CourierService(oms, cache, MockTmsService()).show(session)

    assert "after_verify" not in session.context
