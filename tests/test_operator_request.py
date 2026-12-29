"""Слово «оператор» работает и там, где бот ждёт ввод."""

from unittest.mock import AsyncMock

import pytest

from delivery_bot.dialog.manager import DialogManager, DialogResponse
from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.handlers.dialog import on_text


@pytest.mark.parametrize(
    ("state", "text", "escalated"),
    [
        (DialogState.AWAITING_ORDER_ID, "позовите оператора", True),
        (DialogState.AWAITING_PHONE_LAST4, "Оператор", True),
        (DialogState.AWAITING_PHONE_LAST4, "4567", False),
        (DialogState.FAQ, "«оператор»", True),
        (DialogState.FAQ, "Когда отвечает оператор?", False),
        (DialogState.CHANGE_AWAITING_ADDRESS, "оператор", True),
        (DialogState.CHANGE_AWAITING_ADDRESS, "ул. Операторов, 5", False),
    ],
)
async def test_operator_request(state: DialogState, text: str, escalated: bool) -> None:
    session = DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=state,
        context={"after_verify": "change"},
    )
    message = AsyncMock()
    message.text = text
    reply = DialogResponse(text="ok")
    services = [AsyncMock() for _ in range(8)]
    for service in services:
        service.handle_input.return_value = reply
    escalation = AsyncMock()
    escalation.start.return_value = reply

    await on_text(message, session, DialogManager(), *services, escalation)

    assert escalation.start.await_count == int(escalated)
    assert ("after_verify" in session.context) is not escalated
