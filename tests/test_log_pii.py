"""Логи httpx и uvicorn не содержат Telegram ID и цифр телефона."""

from __future__ import annotations

import logging
import logging.config
from collections.abc import Iterator

import httpx
import pytest
from uvicorn.config import LOGGING_CONFIG

from delivery_bot.config import Settings
from delivery_bot.logging_setup import setup_logging

_PATH = "/oms/v1/orders?phone_last4=4567&owner_order_id=ORD-1002&user_id=593597693"


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """Возвращает обработчики, которые меняют setup_logging и uvicorn."""
    loggers = [logging.getLogger(n) for n in (None, "uvicorn", "uvicorn.access", "uvicorn.error")]
    saved = [(lg, lg.handlers[:], lg.filters[:], lg.level, lg.propagate) for lg in loggers]
    yield
    for lg, handlers, filters, level, propagate in saved:
        lg.handlers[:] = handlers
        lg.filters[:] = filters
        lg.setLevel(level)
        lg.propagate = propagate


def _assert_masked(output: str) -> None:
    assert "phone_last4=***&owner_order_id=ORD-1002&user_id=***" in output
    assert "4567" not in output
    assert "593597693" not in output


async def test_httpx_request_log_is_masked(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging(Settings(log_level="INFO", log_json=True))
    transport = httpx.MockTransport(lambda _: httpx.Response(200))
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        await client.get(_PATH)
    _assert_masked(capsys.readouterr().out)


def test_uvicorn_access_log_is_masked(capsys: pytest.CaptureFixture[str]) -> None:
    logging.config.dictConfig(LOGGING_CONFIG)
    setup_logging(Settings())
    setup_logging(Settings())
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "172.21.0.6:44358", "GET", _PATH, "1.1", 200
    )
    output = capsys.readouterr().out
    _assert_masked(output)
    assert "172.21.0.6:44358" in output
    assert len(logging.getLogger("uvicorn.access").filters) == 1
