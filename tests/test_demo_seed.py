"""Демо-заказы не создаются в production без явного включения."""

from __future__ import annotations

from typing import Literal
from unittest.mock import AsyncMock

import pytest

from delivery_bot import api
from delivery_bot.config import Settings


@pytest.mark.parametrize(
    ("app_env", "seed", "expected"),
    [
        ("local", None, True),
        ("local", False, False),
        ("production", None, False),
        ("production", True, True),
    ],
)
async def test_demo_orders_seeding(
    monkeypatch: pytest.MonkeyPatch,
    app_env: Literal["local", "production"],
    seed: bool | None,
    expected: bool,
) -> None:
    settings = Settings(
        app_env=app_env,
        seed_demo_orders=seed,
        api_key="unique_api_key",
        admin_basic_password="unique_password",
        telegram_bot_token="1:test",
        webapp_dev_bypass=False,
        llm_faq_enabled=False,
    )
    seed_orders, seed_faq = AsyncMock(), AsyncMock()
    monkeypatch.setattr(api, "get_settings", lambda: settings)
    monkeypatch.setattr(api, "seed_orders", seed_orders)
    monkeypatch.setattr(api, "seed_faq", seed_faq)

    app = api.create_api_app()
    async with api.lifespan(app):
        assert app.state.db_ready is True

    assert (seed_orders.await_count == 1) is expected
    seed_faq.assert_awaited_once()
