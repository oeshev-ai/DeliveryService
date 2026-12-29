"""Владение заказом: совпадения last4 недостаточно, нужен полный телефон."""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from delivery_bot.config import get_settings
from delivery_bot.db.base import Base
from delivery_bot.db.models import OrderModel
from delivery_bot.db.session import create_engine, create_session_factory, session_scope
from delivery_bot.integrations.oms.repository import OmsRepository, normalize_phone


@pytest.fixture
async def factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Чистая схема и заказы двух клиентов с одинаковыми last4."""
    get_settings.cache_clear()
    engine = create_engine(get_settings())
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    maker = create_session_factory(engine)
    async with session_scope(maker) as session:
        for order_id, phone in (
            ("ORD-OWN1", "+79001234567"),
            ("ORD-OWN2", "8 (900) 123-45-67"),
            ("ORD-ALIEN", "+79998884567"),
        ):
            session.add(
                OrderModel(
                    id=order_id,
                    phone=phone,
                    status="paid",
                    address="Москва",
                    total_amount=Decimal("100.00"),
                )
            )
    yield maker
    await engine.dispose()


def test_normalize_phone_unifies_russian_prefix() -> None:
    assert normalize_phone("8 (900) 123-45-67") == normalize_phone("+79001234567")
    assert normalize_phone("+79998884567") != normalize_phone("+79001234567")


async def test_list_hides_foreign_orders_with_same_last4(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_scope(factory) as session:
        repo = OmsRepository(session)
        own = await repo.list_by_last4("4567", owner_order_ids=["ORD-OWN1"])
        none = await repo.list_by_last4("4567", owner_order_ids=[])
    assert {o.id for o in own} == {"ORD-OWN1", "ORD-OWN2"}
    assert none == []


async def test_verify_with_owner_requires_full_phone(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_scope(factory) as session:
        repo = OmsRepository(session)
        assert await repo.verify("ORD-OWN2", "4567", owner_order_id="ORD-OWN1") is not None
        assert await repo.verify("ORD-ALIEN", "4567", owner_order_id="ORD-OWN1") is None
        assert await repo.verify("ORD-OWN1", "4567", owner_order_id="ORD-NONE") is None
