from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from ninja import Schema


class MessageOut(Schema):
    detail: str


# ── Tags ─────────────────────────────────────────────────────────────────────

class QuestionTagIn(Schema):
    tag_type: str
    tag_name: str


class QuestionTagOut(Schema):
    id: int
    tag_type: str
    tag_name: str


# ── Question ─────────────────────────────────────────────────────────────────

class QuestionCreateIn(Schema):
    body: str
    media_url: Optional[str] = None
    media_type: str = ""
    options: list[Any] = []
    correct_index: Optional[int] = None
    correct_value: str = ""
    hints: list[Any] = []
    explanation: str = ""
    tag_ids: list[int] = []


class QuestionUpdateIn(Schema):
    body: Optional[str] = None
    media_url: Optional[str] = None
    media_type: Optional[str] = None
    options: Optional[list[Any]] = None
    correct_index: Optional[int] = None
    correct_value: Optional[str] = None
    hints: Optional[list[Any]] = None
    explanation: Optional[str] = None
    tag_ids: Optional[list[int]] = None


class QuestionOut(Schema):
    id: UUID
    created_by_id: UUID
    body: str
    media_url: Optional[str]
    media_type: str
    options: list[Any]
    correct_index: Optional[int]
    correct_value: str
    hints: list[Any]
    explanation: str
    tags: List[QuestionTagOut] = []
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def resolve_tags(obj):
        return obj.tags.all()
