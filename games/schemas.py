from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from ninja import Schema
from pydantic import field_validator

from games.models import MAX_TIME_PER_QUESTION_MS, MIN_TIME_PER_QUESTION_MS
from questions.schemas import QuestionOut


def _validate_time_per_question_ms(v):
    if v is not None and not (MIN_TIME_PER_QUESTION_MS <= v <= MAX_TIME_PER_QUESTION_MS):
        raise ValueError(
            f"time_per_question_ms must be between {MIN_TIME_PER_QUESTION_MS} "
            f"and {MAX_TIME_PER_QUESTION_MS}."
        )
    return v


# ── Game ─────────────────────────────────────────────────────────────────────

class GameCreateIn(Schema):
    title: str
    description: str = ""
    max_players: int = 500


class GameUpdateIn(Schema):
    title: Optional[str] = None
    description: Optional[str] = None
    max_players: Optional[int] = None


class GameOut(Schema):
    id: UUID
    title: str
    description: str
    status: str
    created_by_id: UUID
    scheduled_at: Optional[datetime]
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    max_players: int
    join_code: str
    created_at: datetime
    updated_at: datetime


class RoundOut(Schema):
    id: UUID
    order: int
    profile_type: str
    name: str
    question_count: int
    time_per_question_ms: int
    mid_leaderboard: bool
    scoring_config: dict[str, Any]
    actual_question_count: int = 0

    @staticmethod
    def resolve_actual_question_count(obj):
        return obj.round_questions.count()


class GameDetailOut(GameOut):
    rounds: list[RoundOut] = []


class MessageOut(Schema):
    detail: str


# ── Round ────────────────────────────────────────────────────────────────────

class RoundCreateIn(Schema):
    order: int
    profile_type: str
    name: str
    question_count: int
    time_per_question_ms: int
    mid_leaderboard: bool = False
    scoring_config: dict[str, Any] = {}

    _validate_time = field_validator('time_per_question_ms')(_validate_time_per_question_ms)


class RoundUpdateIn(Schema):
    order: Optional[int] = None
    profile_type: Optional[str] = None
    name: Optional[str] = None
    question_count: Optional[int] = None
    time_per_question_ms: Optional[int] = None
    mid_leaderboard: Optional[bool] = None
    scoring_config: Optional[dict[str, Any]] = None

    _validate_time = field_validator('time_per_question_ms')(_validate_time_per_question_ms)


class ReorderIn(Schema):
    ordered_ids: list[UUID]


# ── Round questions (links into the reusable question bank) ──────────────────

class RoundQuestionAddIn(Schema):
    question_id: UUID
    order: int


class RoundQuestionOut(Schema):
    id: UUID
    order: int
    question: QuestionOut


# ── Prize ────────────────────────────────────────────────────────────────────

class PrizeCreateIn(Schema):
    rank: int
    label: str
    value_display: str
    claim_url: Optional[str] = None
    claim_type: str
    claim_code: Optional[str] = None


class PrizeUpdateIn(Schema):
    rank: Optional[int] = None
    label: Optional[str] = None
    value_display: Optional[str] = None
    claim_url: Optional[str] = None
    claim_type: Optional[str] = None
    claim_code: Optional[str] = None


class PrizeOut(Schema):
    id: UUID
    rank: int
    label: str
    value_display: str
    claim_url: Optional[str]
    claim_type: str
    claim_code: Optional[str]


# ── Players / session / leaderboard ─────────────────────────────────────────

class JoinIn(Schema):
    join_code: str


class PlayerOut(Schema):
    id: UUID
    user_id: UUID
    username: str
    display_name: str
    joined_at: datetime

    @staticmethod
    def resolve_username(obj):
        return obj.user.username

    @staticmethod
    def resolve_display_name(obj):
        return obj.user.display_name


class SessionOut(Schema):
    game_id: UUID
    status: str
    player_count: int
    peak_player_count: int
    completed_at: Optional[datetime]


class LeaderboardOut(Schema):
    game_id: UUID
    final_leaderboard: list[Any]


class SessionEndedIn(Schema):
    player_count: int = 0
    peak_player_count: int = 0
    final_leaderboard: list[Any] = []


# ── Media ────────────────────────────────────────────────────────────────────

class MediaUploadIn(Schema):
    filename: str
    content_type: str
    media_type: str  # "image" | "audio"
    file_size: int


class MediaUploadOut(Schema):
    upload_url: str
    fields: dict[str, Any]
    expires_in: int
