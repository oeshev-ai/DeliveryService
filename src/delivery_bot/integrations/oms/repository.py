"""Репозиторий заказов для mock OMS (чтение из PostgreSQL)."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import cast

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased, selectinload

from delivery_bot.db.models import IdempotentOperationModel, OrderModel
from delivery_bot.integrations.oms.schemas import (
    OrderDTO,
    OrderItemDTO,
    OrderPublicDTO,
    OrderSummaryDTO,
)
from delivery_bot.services.order_policy import OrderStatus

_IN_TRANSIT = {
    OrderStatus.HANDED_TO_COURIER.value,
    OrderStatus.DELIVERING.value,
}


def phone_last4(phone: str) -> str:
    """Возвращает последние 4 цифры телефона."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits[-4:] if len(digits) >= 4 else digits


def normalize_phone(phone: str) -> str:
    """Цифры телефона; российский префикс ``8`` приводится к ``7``."""
    digits = re.sub(r"[^0-9]", "", phone)
    return re.sub(r"^8([0-9]{10})$", r"7\1", digits)


def _normalized_phone_sql(phone: InstrumentedAttribute[str]) -> ColumnElement[str]:
    """SQL-выражение с тем же правилом, что у ``normalize_phone``."""
    digits = func.regexp_replace(phone, "[^0-9]", "", "g")
    return func.regexp_replace(digits, "^8([0-9]{10})$", r"7\1")


def _same_phone_as(last4: str, owner_order_ids: Collection[str]) -> ColumnElement[bool]:
    """Условие: полный телефон заказа совпадает с телефоном одного из ``owner_order_ids``."""
    owner = aliased(OrderModel)
    owner_phones = select(_normalized_phone_sql(owner.phone)).where(
        owner.id.in_([oid.upper() for oid in owner_order_ids]),
        owner.phone_last4 == last4,
    )
    return _normalized_phone_sql(OrderModel.phone).in_(owner_phones)


def to_order_dto(order: OrderModel) -> OrderDTO:
    """ORM → DTO."""
    return OrderDTO(
        id=order.id,
        status=order.status,
        address=order.address,
        delivery_slot=order.delivery_slot,
        eta_minutes=order.eta_minutes,
        courier_name=order.courier_name,
        courier_phone=order.courier_phone,
        total_amount=order.total_amount,
        phone_last4=phone_last4(order.phone),
        items=[
            OrderItemDTO(
                id=i.id,
                name=i.name,
                quantity=i.quantity,
                price=i.price,
                available=i.available,
            )
            for i in order.items
        ],
    )


class OmsRepository:
    """Доступ к заказам в БД (серверная сторона mock OMS)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, order_id: str, *, for_update: bool = False) -> OrderModel | None:
        """Заказ с позициями; ``for_update`` блокирует строку до конца транзакции.

        Блокировка нужна перед изменением: параллельный запрос дождётся коммита
        и увидит уже новый статус, а не проведёт второй возврат.
        """
        stmt = (
            select(OrderModel)
            .where(OrderModel.id == order_id.upper())
            .options(selectinload(OrderModel.items))
        )
        if for_update:
            stmt = stmt.with_for_update()
        return cast(OrderModel | None, await self._session.scalar(stmt))

    async def get_operation(self, key: str) -> IdempotentOperationModel | None:
        """Уже выполненная операция с этим ключом."""
        return await self._session.get(IdempotentOperationModel, key)

    def add_operation(self, key: str, *, order_id: str, payment_id: str | None = None) -> None:
        """Отмечает операцию выполненной в текущей транзакции."""
        self._session.add(
            IdempotentOperationModel(key=key, order_id=order_id, payment_id=payment_id)
        )

    async def get_public(self, order_id: str) -> OrderPublicDTO | None:
        order = await self.get_by_id(order_id)
        if order is None:
            return None
        in_transit = order.status in _IN_TRANSIT
        return OrderPublicDTO(
            id=order.id,
            in_transit=in_transit,
            status_label="в пути" if in_transit else "не в пути",
        )

    async def verify(
        self,
        order_id: str,
        last4: str,
        *,
        owner_order_id: str | None = None,
    ) -> OrderDTO | None:
        """Проверяет last4, а с ``owner_order_id`` — и полный телефон.

        ``owner_order_id`` — уже подтверждённый заказ клиента: last4 совпадают
        и у разных людей, поэтому для «других заказов» их недостаточно.
        """
        order = await self.get_by_id(order_id)
        if order is None:
            return None
        if phone_last4(order.phone) != last4:
            return None
        if owner_order_id is not None:
            owner = await self.get_by_id(owner_order_id)
            if owner is None or normalize_phone(owner.phone) != normalize_phone(order.phone):
                return None
        return to_order_dto(order)

    async def list_by_last4(
        self,
        last4: str,
        *,
        limit: int = 10,
        owner_order_ids: Collection[str] | None = None,
    ) -> list[OrderSummaryDTO]:
        """Краткий список заказов; параметры — как у ``list_full_by_last4``."""
        orders = await self.list_full_by_last4(last4, limit=limit, owner_order_ids=owner_order_ids)
        return [
            OrderSummaryDTO(
                id=o.id,
                status=o.status,
                eta_minutes=o.eta_minutes,
                total_amount=o.total_amount,
            )
            for o in orders
        ]

    async def list_full_by_last4(
        self,
        last4: str,
        *,
        limit: int = 10,
        owner_order_ids: Collection[str] | None = None,
    ) -> list[OrderModel]:
        """Полные заказы по last4 одним SQL-запросом с ``selectinload(items)``.

        Фильтр — равенство по хранимой колонке ``orders.phone_last4``
        (то же правило, что у ``phone_last4``). Лимит применяется уже к совпадениям.
        С ``owner_order_ids`` остаются только заказы, чей полный телефон совпадает
        с телефоном одного из этих (подтверждённых клиентом) заказов.
        """
        stmt = (
            select(OrderModel)
            .where(OrderModel.phone_last4 == last4)
            .options(selectinload(OrderModel.items))
            .order_by(OrderModel.created_at.desc())
            .limit(limit)
        )
        if owner_order_ids is not None:
            stmt = stmt.where(_same_phone_as(last4, owner_order_ids))
        return list((await self._session.scalars(stmt)).all())

    async def is_owned(
        self,
        order_id: str,
        last4: str,
        owner_order_ids: Collection[str],
    ) -> bool:
        """True, если полный телефон заказа тот же, что у подтверждённых клиентом."""
        stmt = select(OrderModel.id).where(
            OrderModel.id == order_id.upper(),
            OrderModel.phone_last4 == last4,
            _same_phone_as(last4, owner_order_ids),
        )
        return await self._session.scalar(stmt) is not None
