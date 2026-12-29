"""Тесты маскирования PII."""

import pytest

from delivery_bot.security.pii import (
    mask_last4,
    mask_phone,
    mask_pii_in_mapping,
    mask_pii_in_text,
    mask_redis_url,
    mask_token,
)


def test_mask_phone() -> None:
    assert mask_phone("+79001234567") == "***4567"
    assert mask_phone("12") == "***"


def test_mask_last4() -> None:
    assert mask_last4("4567") == "****"


def test_mask_token() -> None:
    assert mask_token("dev_api_key_change_me").startswith("dev_")


def test_mask_redis_url() -> None:
    masked = mask_redis_url("redis://:secret@redis:6379/0")
    assert "secret" not in masked
    assert "redis" in masked


def test_mask_pii_in_mapping() -> None:
    data = {
        "phone": "+79001234567",
        "phone_last4": "4567",
        "message": "call +79001234567 please",
        "nested": {"api_key": "supersecret"},
    }
    out = mask_pii_in_mapping(data)
    assert out["phone"] == "***4567"
    assert out["phone_last4"] == "****"
    assert "***4567" in out["message"]
    assert out["nested"]["api_key"].startswith("supe")


@pytest.mark.parametrize(
    "text",
    ["2026-12-29T10:11:12.123456Z", "2026-12-29 10:11:12", "date=2026-12-29"],
)
def test_dates_are_not_masked(text: str) -> None:
    assert mask_pii_in_text(text) == text


@pytest.mark.parametrize(
    "phone",
    ["+79001234567", "89001234567", "+7 (900) 123-45-67", "8-900-123-45-67", "2026123-45-67"],
)
def test_phone_next_to_date_is_masked(phone: str) -> None:
    masked = mask_pii_in_text(f"2026-12-29 {phone}")
    assert masked.endswith("***4567")
    assert "123" not in masked
