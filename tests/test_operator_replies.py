"""Ответ оператора доходит до клиента и после закрытия тикета."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from delivery_bot import worker
from delivery_bot.config import Settings, get_settings
from delivery_bot.db.base import Base
from delivery_bot.db.models import EscalationTicketModel
from delivery_bot.db.session import create_engine, create_session_factory, session_scope
from delivery_bot.dialog.session import DialogSession
from delivery_bot.dialog.states import DialogState
from delivery_bot.integrations.crm.client import CrmClient, CrmError
from delivery_bot.integrations.crm.repository import CrmRepository
from delivery_bot.services.escalation import EscalationService


async def test_reply_is_sent_after_ticket_is_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    engine = create_engine(get_settings())
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = create_session_factory(engine)
    async with session_scope(factory) as session:
        repo = CrmRepository(session)
        for user_id, days_ago in (("100", 0), ("200", 3)):
            ticket = await repo.create_ticket(
                channel="telegram",
                user_id=user_id,
                order_id=None,
                reason="operator",
                transcript="",
                initial_message="Помогите",
            )
            await repo.add_message(ticket.id, sender="operator", body="Сумма < 500")
            await repo.resolve_ticket(ticket.id)
            row = await session.get(EscalationTicketModel, ticket.id)
            assert row is not None
            row.resolved_at = datetime.now(UTC) - timedelta(days=days_ago)

    bot = MagicMock(send_message=AsyncMock(), session=AsyncMock())
    monkeypatch.setattr(worker, "Bot", MagicMock(return_value=bot))
    ctx = {"settings": Settings(telegram_bot_token="1:test"), "session_factory": factory}
    await worker.process_operator_replies(ctx)
    await worker.process_operator_replies(ctx)

    bot.send_message.assert_awaited_once()
    user_id, body = bot.send_message.await_args.args
    assert user_id == 100
    assert "Сумма &lt; 500" in body
    await engine.dispose()


@pytest.mark.parametrize("crm_down", [False, True])
async def test_message_to_resolved_ticket_leaves_handoff(crm_down: bool) -> None:
    crm = AsyncMock(spec=CrmClient)
    crm.add_message.side_effect = CrmError("CRM error 404")
    crm.get_active_ticket.return_value = None
    if crm_down:
        crm.get_active_ticket.side_effect = CrmError("CRM unavailable")
    session = DialogSession(
        channel="telegram",
        user_id="1",
        consent_accepted=True,
        state=DialogState.OPERATOR_HANDOFF,
        context={"escalation_ticket_id": 7},
    )
    resp = await EscalationService(crm).handle_input(session, "Ещё вопрос")
    if crm_down:
        assert session.state == DialogState.OPERATOR_HANDOFF
    else:
        assert session.state == DialogState.MAIN_MENU
        assert "закрыл заявку" in resp.text
        assert "escalation_ticket_id" not in session.context
