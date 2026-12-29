"""Схемы FAQ knowledge base."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class FaqArticleDTO(BaseModel):
    id: int
    slug: str
    title: str
    category: str
    question: str
    answer: str
    keywords: str = ""
    is_active: bool = True


class FaqArticleCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=256)
    category: str = Field(min_length=2, max_length=64)
    question: str = Field(min_length=2)
    answer: str = Field(min_length=2)
    keywords: str = ""
    is_active: bool = True


class FaqArticleUpdate(BaseModel):
    """Частичное обновление: поле можно не передавать, но нельзя обнулить."""

    title: str | None = Field(default=None, min_length=2, max_length=256)
    category: str | None = Field(default=None, min_length=2, max_length=64)
    question: str | None = Field(default=None, min_length=2)
    answer: str | None = Field(default=None, min_length=2)
    keywords: str | None = None
    is_active: bool | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _reject_null(cls, value: object) -> object:
        """Колонки в БД обязательные: явный null иначе даёт ошибку 500."""
        if value is None:
            raise ValueError("null is not allowed, omit the field instead")
        return value


class FaqHitDTO(BaseModel):
    article: FaqArticleDTO
    score: float


class FaqSearchResponse(BaseModel):
    query: str
    hits: list[FaqHitDTO]
    best: FaqHitDTO | None = None


class FaqAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class FaqAskResponse(BaseModel):
    ok: bool
    answer: str
    confidence: float
    source: str  # keyword | llm | none
    article_id: int | None = None
    suggestions: list[FaqArticleDTO] = Field(default_factory=list)
    escalate: bool = False
