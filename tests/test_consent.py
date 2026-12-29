"""Отзыв согласия на обработку ПДн."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fakeredis.aioredis import FakeRedis

from delivery_bot.dialog import texts
from delivery_bot.dialog.intents import Intent, IntentMatch
from delivery_bot.dialog.limits import AttemptLimiter
from delivery_bot.dialog.manager import DialogManager
from delivery_bot.dialog.session import DialogSession, RedisSessionStore
from delivery_bot.dialog.states import DialogState
from delivery_bot.handlers.dialog import (
    _requires_consent,
    on_callback,
    on_callback_without_consent,
    router,
)
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.services.order_status import OrderStatusService
from delivery_bot.webapp.bindings import WebAppBindingStore


def _match(intent: Intent) -> IntentMatch:
    return IntentMatch(intent=intent, confidence=1.0, source="callback")


async def test_declined_consent_stays_declined() -> None:
    redis = FakeRedis(decode_responses=True)
    store = RedisSessionStore(redis)
    manager = DialogManager()
    session = await store.get("telegram", "1")
    manager.handle_intent(session, _match(Intent.CONSENT_ACCEPT))
    session.context["phone_last4"] = "4567"
    await store.save(session)
    assert (await store.get("telegram", "1")).consent_accepted is True

    manager.handle_intent(session, _match(Intent.CONSENT_DECLINE))
    await store.save(session)

    restored = await store.get("telegram", "1")
    assert restored.consent_accepted is False
    assert restored.context == {}
    await store.clear_session("telegram", "1")
    assert (await store.get("telegram", "1")).state == DialogState.AWAITING_CONSENT
    await redis.aclose()


@pytest.mark.parametrize(
    ("data", "accepted", "blocked"),
    [
        ("order:select:ORD-1001", False, True),
        ("cancel:confirm", False, True),
        ("consent:accept", False, False),
        ("menu:main", False, False),
        ("order:select:ORD-1001", True, False),
    ],
)
def test_scenario_buttons_require_consent(data: str, accepted: bool, blocked: bool) -> None:
    query = AsyncMock()
    query.data = data
    session = DialogSession(channel="telegram", user_id="1", consent_accepted=accepted)
    assert _requires_consent(query, session) is blocked


async def test_button_without_consent_asks_for_it() -> None:
    assert router.callback_query.handlers[0].callback is on_callback_without_consent
    query = AsyncMock()
    session = DialogSession(channel="telegram", user_id="1", state=DialogState.MAIN_MENU)
    await on_callback_without_consent(query, session)
    assert query.message.answer.await_args.args[0] == texts.CONSENT_TEXT
    assert session.state == DialogState.AWAITING_CONSENT


async def test_decline_after_session_expiry_closes_mini_app() -> None:
    redis = FakeRedis(decode_responses=True)
    bindings = WebAppBindingStore(redis)
    await bindings.grant("1", order_id="ORD-1001", phone_last4="4567")
    session = DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=DialogState.SESSION_EXPIRED,
    )
    query = AsyncMock()
    query.data = "consent:decline"
    status_service = OrderStatusService(
        AsyncMock(spec=OmsClient),
        AsyncMock(spec=OrderStatusCache),
        AsyncMock(spec=AttemptLimiter),
        bindings=bindings,
    )
    services = [AsyncMock() for _ in range(8)]
    await on_callback(query, session, DialogManager(), status_service, *services)

    assert session.consent_accepted is False
    assert await bindings.can_access("1", "ORD-1001") is False
    await redis.aclose()
