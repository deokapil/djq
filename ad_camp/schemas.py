from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from ninja import Schema
from pydantic import field_validator

from ad_camp.models import AdCampaign, AdCreative


class CampaignCreate(Schema):
    owner_type: str
    name: str
    advertiser_name: str
    description: str = ""
    status: str = AdCampaign.Status.DRAFT
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    budget: Optional[Decimal] = None
    impression_limit: Optional[int] = None

    @field_validator("owner_type")
    @classmethod
    def owner_type_valid(cls, v):
        if v not in (AdCampaign.OwnerType.PLATFORM, AdCampaign.OwnerType.CREATOR):
            raise ValueError("owner_type must be 'platform' or 'creator'.")
        return v

    @field_validator("status")
    @classmethod
    def status_valid(cls, v):
        allowed = {AdCampaign.Status.DRAFT, AdCampaign.Status.ACTIVE}
        if v not in allowed:
            raise ValueError("status must be 'draft' or 'active' on creation.")
        return v


class CampaignUpdate(Schema):
    name: Optional[str] = None
    advertiser_name: Optional[str] = None
    description: Optional[str] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    budget: Optional[Decimal] = None
    impression_limit: Optional[int] = None


class CampaignOut(Schema):
    id: UUID
    owner_type: str
    owner_id: Optional[UUID]
    name: str
    advertiser_name: str
    description: str
    status: str
    starts_at: Optional[datetime]
    ends_at: Optional[datetime]
    budget: Optional[Decimal]
    impression_limit: Optional[int]
    created_at: datetime
    updated_at: datetime


class CampaignListFilters(Schema):
    owner_type: Optional[str] = None
    status: Optional[str] = None
    advertiser_name: Optional[str] = None
    search: Optional[str] = None


class CreativeCreate(Schema):
    headline: str = ""
    description: str = ""
    media_type: str
    media_url: Optional[str] = None
    click_url: Optional[str] = None
    duration_seconds: int = 10
    is_active: bool = True
    metadata: dict[str, Any] = {}

    @field_validator("media_type")
    @classmethod
    def media_type_valid(cls, v):
        if v not in (AdCreative.MediaType.IMAGE, AdCreative.MediaType.VIDEO, AdCreative.MediaType.TEXT):
            raise ValueError("media_type must be 'image', 'video', or 'text'.")
        return v

    @field_validator("duration_seconds")
    @classmethod
    def duration_positive(cls, v):
        if v < 1:
            raise ValueError("duration_seconds must be at least 1.")
        return v


class CreativeUpdate(Schema):
    headline: Optional[str] = None
    description: Optional[str] = None
    media_type: Optional[str] = None
    media_url: Optional[str] = None
    click_url: Optional[str] = None
    duration_seconds: Optional[int] = None
    is_active: Optional[bool] = None
    metadata: Optional[dict[str, Any]] = None

    @field_validator("media_type")
    @classmethod
    def media_type_valid(cls, v):
        if v is None:
            return v
        if v not in (AdCreative.MediaType.IMAGE, AdCreative.MediaType.VIDEO, AdCreative.MediaType.TEXT):
            raise ValueError("media_type must be 'image', 'video', or 'text'.")
        return v

    @field_validator("duration_seconds")
    @classmethod
    def duration_positive(cls, v):
        if v is not None and v < 1:
            raise ValueError("duration_seconds must be at least 1.")
        return v


class CreativeOut(Schema):
    id: UUID
    campaign_id: UUID
    headline: str
    description: str
    media_type: str
    media_url: Optional[str]
    click_url: Optional[str]
    duration_seconds: int
    is_active: bool
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class GameAdBreakCreate(Schema):
    after_round_id: UUID
    campaign_id: UUID
    enabled: bool = True
    max_ads: int = 1
    max_duration_seconds: int = 30
    skip_after_seconds: int = 5

    @field_validator("max_ads")
    @classmethod
    def max_ads_positive(cls, v):
        if v < 1:
            raise ValueError("max_ads must be at least 1.")
        return v

    @field_validator("max_duration_seconds", "skip_after_seconds")
    @classmethod
    def duration_positive(cls, v):
        if v is not None and v < 1:
            raise ValueError("Duration fields must be at least 1.")
        return v


class GameAdBreakUpdate(Schema):
    campaign_id: Optional[UUID] = None
    enabled: Optional[bool] = None
    max_ads: Optional[int] = None
    max_duration_seconds: Optional[int] = None
    skip_after_seconds: Optional[int] = None

    @field_validator("max_ads")
    @classmethod
    def max_ads_positive(cls, v):
        if v is not None and v < 1:
            raise ValueError("max_ads must be at least 1.")
        return v

    @field_validator("max_duration_seconds", "skip_after_seconds")
    @classmethod
    def duration_positive(cls, v):
        if v is not None and v < 1:
            raise ValueError("Duration fields must be at least 1.")
        return v


class GameAdBreakOut(Schema):
    id: UUID
    game_id: UUID
    after_round_id: UUID
    campaign_id: UUID
    enabled: bool
    max_ads: int
    max_duration_seconds: int
    skip_after_seconds: int
    created_at: datetime
    updated_at: datetime


class AdPreviewOut(Schema):
    campaign_id: UUID
    campaign_name: str
    creative_id: UUID
    headline: str
    description: str
    media_type: str
    media_url: Optional[str]
    click_url: Optional[str]
    duration_seconds: int


class AdImpressionCreate(Schema):
    creative_id: UUID
    game_id: UUID
    player_id: Optional[UUID] = None
    viewed_duration_seconds: int = 0


class AdImpressionOut(Schema):
    id: UUID
    creative_id: UUID
    game_id: UUID
    player_id: Optional[UUID]
    shown_at: datetime
    viewed_duration_seconds: int
    completed: bool
    clicked: bool
    clicked_at: Optional[datetime]


class MessageOut(Schema):
    detail: str
