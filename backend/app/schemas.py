from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    phone: str = Field(min_length=3)


class EmbedInitRequest(BaseModel):
    user_id: str | None = None
    phone: str | None = None
    session_id: int | None = None
    source_product_id: str | None = None
    source_product_name: str | None = None
    source_page: str | None = None
    channel: str | None = None
    entry: str | None = None
    utm: dict[str, Any] | None = None


class SendMessageRequest(BaseModel):
    content: str = ""
    image_url: str | None = None


class HumanReplyRequest(BaseModel):
    content: str = Field(min_length=1)


class ConsentRequest(BaseModel):
    user_id: int
    consent_type: str
    granted: bool = True
    consent_version: str = "v1"
    source: str | None = None


class QualityReviewRequest(BaseModel):
    reviewer: str | None = None
    score: int | None = None
    issue_type: str | None = None
    comment: str | None = None
