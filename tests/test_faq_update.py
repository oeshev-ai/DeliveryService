"""Проверка полей при обновлении статьи FAQ."""

from collections.abc import AsyncIterator
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from delivery_bot.api import admin_faq_routes
from delivery_bot.api.oms_routes import get_db_session


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"title": None}, 422),
        ({"is_active": None}, 422),
        ({"title": "я" * 257}, 422),
        ({"title": "Оплата"}, 200),
        ({"keywords": ""}, 200),
        ({}, 200),
    ],
)
def test_update_rejects_invalid_fields(
    monkeypatch: pytest.MonkeyPatch,
    body: dict[str, object],
    expected: int,
) -> None:
    row = SimpleNamespace(
        id=1,
        slug="payment",
        title="Оплата",
        category="payment",
        question="Как оплатить?",
        answer="Картой",
        keywords="",
        is_active=True,
    )
    repo = AsyncMock()
    repo.get.return_value = row
    repo.update.return_value = row
    monkeypatch.setattr(admin_faq_routes, "FaqRepository", lambda _session: repo)

    async def fake_session() -> AsyncIterator[AsyncMock]:
        yield AsyncMock()

    app = FastAPI()
    app.include_router(admin_faq_routes.router)
    app.dependency_overrides[get_db_session] = fake_session
    app.dependency_overrides[admin_faq_routes._require_admin] = lambda: None
    response = TestClient(app).put("/admin/v1/faq/articles/1", json=body)

    assert response.status_code == expected
