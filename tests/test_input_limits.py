"""Слишком короткий и слишком длинный ввод: бот отвечает, а не падает.

HTTP-клиенты настоящие: именно они собирают запрос и бросали ValidationError.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from delivery_bot.dialog.limits import AttemptLimiter
from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.integrations.crm.client import CrmClient
from delivery_bot.integrations.crm.schemas import CreateEscalationTicketRequest
from delivery_bot.integrations.faq.client import FaqClient
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.services.escalation import EscalationService
from delivery_bot.services.faq import FaqService
from delivery_bot.services.order_change import OrderChangeService
from delivery_bot.services.order_status import OrderStatusService


def _session(state: DialogState, **context: str) -> DialogSession:
    return DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=state,
        context=dict(context),
    )


@pytest.mark.parametrize(("text", "expected"), [("дом", "короткий"), ("а" * 501, "длинный")])
async def test_address_length_is_explained(text: str, expected: str) -> None:
    service = OrderChangeService(OmsClient("http://test", "key"), AsyncMock(spec=OrderStatusCache))
    session = _session(DialogState.CHANGE_AWAITING_ADDRESS, verified_order_id="ORD-1002")
    resp = await service.handle_input(session, text)
    assert expected in resp.text
    assert session.state == DialogState.CHANGE_AWAITING_ADDRESS


@pytest.mark.parametrize(("text", "expected"), [("?", "подробнее"), ("а" * 1001, "длинный")])
async def test_faq_question_length_is_explained(text: str, expected: str) -> None:
    session = _session(DialogState.FAQ)
    resp = await FaqService(FaqClient("http://test", "key")).handle_input(session, text)
    assert expected in resp.text


@pytest.mark.parametrize(
    "state", [DialogState.ESCALATION_AWAITING_DESCRIPTION, DialogState.OPERATOR_HANDOFF]
)
async def test_long_operator_message_is_explained(state: DialogState) -> None:
    session = _session(state, escalation_ticket_id="7")
    service = EscalationService(CrmClient("http://test", "key"))
    resp = await service.handle_input(session, "а" * 4001)
    assert "длинное" in resp.text
    assert session.state == state


async def test_long_faq_reason_fits_ticket_column() -> None:
    crm = AsyncMock(spec=CrmClient)
    session = _session(
        DialogState.ESCALATION_AWAITING_DESCRIPTION,
        escalation_reason="faq:" + "а" * 120,
    )
    await EscalationService(crm).handle_input(session, "Нужна помощь")
    payload = crm.create_ticket.await_args.args[0]
    assert isinstance(payload, CreateEscalationTicketRequest)
    assert len(payload.reason) == 64


async def test_non_ascii_digits_are_not_last4() -> None:
    limiter = AsyncMock(spec=AttemptLimiter)
    limiter.check.return_value.allowed = True
    service = OrderStatusService(
        OmsClient("http://test", "key"), AsyncMock(spec=OrderStatusCache), limiter
    )
    session = _session(DialogState.AWAITING_PHONE_LAST4, pending_order_id="ORD-1001")
    resp = await service.handle_input(session, "²²²²")
    assert "4 цифры" in resp.text
