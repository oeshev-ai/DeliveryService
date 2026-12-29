"""Пользовательский текст в сообщениях бота не ломает HTML-разметку Telegram."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock

from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.integrations.crm.client import CrmClient
from delivery_bot.integrations.oms.cache import OrderStatusCache
from delivery_bot.integrations.oms.change_schemas import (
    AddressQuoteResponse,
    ApplyAddressChangeResponse,
)
from delivery_bot.integrations.oms.client import OmsClient
from delivery_bot.integrations.oms.post_delivery_client import PostDeliveryClient
from delivery_bot.integrations.oms.schemas import OrderDTO, OrderItemDTO
from delivery_bot.services.claim import ClaimService
from delivery_bot.services.escalation import EscalationService
from delivery_bot.services.order_cancel import OrderCancelService
from delivery_bot.services.order_change import OrderChangeService
from delivery_bot.services.status_formatter import format_order_status

_RAW = "Москва <подъезд 3> & двор"
_SAFE = "Москва &lt;подъезд 3&gt; &amp; двор"


def _order() -> OrderDTO:
    return OrderDTO(
        id="ORD-1002",
        status="paid",
        address=_RAW,
        total_amount=Decimal("500"),
        phone_last4="4567",
        courier_name=_RAW,
        items=[OrderItemDTO(id=1, name=_RAW, quantity=1, price=Decimal("500"))],
    )


def _session(state: DialogState, **context: str) -> DialogSession:
    return DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=state,
        context={"verified_order_id": "ORD-1002", "phone_last4": "4567", **context},
    )


def _cache() -> AsyncMock:
    cache = AsyncMock(spec=OrderStatusCache)
    cache.get.return_value = _order()
    return cache


def test_order_status_escapes_address_courier_and_items() -> None:
    text = format_order_status(_order())
    assert text.count(_SAFE) == 3
    assert _RAW not in text


async def test_new_address_is_escaped_but_saved_as_typed() -> None:
    oms = AsyncMock(spec=OmsClient)
    oms.quote_address.return_value = AddressQuoteResponse(
        ok=True,
        in_zone=True,
        surcharge=Decimal("250"),
        message="Доплата",
        normalized_address=_RAW,
        can_change_address=True,
    )
    oms.change_address.return_value = ApplyAddressChangeResponse(
        ok=True, message="Адрес обновлён.", order=_order()
    )
    service = OrderChangeService(oms, _cache())
    session = _session(DialogState.CHANGE_AWAITING_ADDRESS, change_order_id="ORD-1002")
    quote = await service.handle_input(session, _RAW)
    applied = await service.handle_callback(session, "change:pay_confirm")
    assert _SAFE in quote.text and _RAW not in quote.text
    assert _SAFE in applied.text and _RAW not in applied.text
    assert oms.change_address.await_args.args[1] == _RAW


async def test_comments_and_context_are_escaped() -> None:
    cancel = OrderCancelService(AsyncMock(spec=OmsClient), _cache())
    session = _session(DialogState.CANCEL_AWAITING_COMMENT, cancel_reason="other")
    assert _SAFE in (await cancel.handle_input(session, _RAW)).text

    claim = ClaimService(AsyncMock(spec=OmsClient), AsyncMock(spec=PostDeliveryClient), _cache())
    session = _session(DialogState.CLAIM, claim_reason="other")
    assert _SAFE in (await claim.handle_input(session, _RAW)).text

    crm = AsyncMock(spec=CrmClient)
    crm.get_active_ticket.return_value = None
    session = _session(DialogState.MAIN_MENU, escalation_reason=f"faq:{_RAW}")
    assert _SAFE in (await EscalationService(crm).start(session)).text
