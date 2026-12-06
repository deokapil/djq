import logging
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.models import Role
from ad_camp.models import AdCampaign, AdCreative, AdImpression, GameAdBreak
from games.models import Game, GamePlayer, Round

logger = logging.getLogger("ad_camp")


class AdError(Exception):
    """Base exception for advertising domain errors."""


class CampaignStatusError(AdError):
    """Raised for invalid campaign status transitions."""


class PermissionError(AdError):
    """Raised when a user lacks permission for an action."""


# ── Campaign helpers ─────────────────────────────────────────────────────────

def _is_admin(user) -> bool:
    return user.role == Role.ADMIN


def _assert_can_manage_campaign(user, campaign: AdCampaign):
    if not campaign.can_be_managed_by(user):
        raise PermissionError("You do not have permission to manage this campaign.")


def _assert_campaign_owner_is_user(user, campaign: AdCampaign):
    if campaign.owner_id != user.id:
        raise PermissionError("Only the campaign owner can perform this action.")


# ── Campaign lifecycle ───────────────────────────────────────────────────────

def create_campaign(user, *, owner_type: str, name: str, advertiser_name: str, **fields) -> AdCampaign:
    is_admin = _is_admin(user)
    if owner_type == AdCampaign.OwnerType.PLATFORM and not is_admin:
        raise PermissionError("Only platform administrators can create platform campaigns.")

    owner = None if owner_type == AdCampaign.OwnerType.PLATFORM else user
    if owner_type == AdCampaign.OwnerType.CREATOR and user.id is None:
        raise PermissionError("Authenticated user required to create creator campaigns.")

    status = fields.get("status", AdCampaign.Status.DRAFT)
    if status == AdCampaign.Status.ACTIVE:
        if owner_type == AdCampaign.OwnerType.CREATOR:
            raise CampaignStatusError("Creator campaigns must be approved before activation.")

    campaign = AdCampaign(
        owner_type=owner_type,
        owner=owner,
        name=name,
        advertiser_name=advertiser_name,
        **fields,
    )
    with transaction.atomic():
        campaign.full_clean()
        campaign.save()
    return campaign


def update_campaign(user, campaign: AdCampaign, **changes) -> AdCampaign:
    _assert_can_manage_campaign(user, campaign)

    # Status must be changed via dedicated lifecycle endpoints.
    changes.pop("status", None)
    changes.pop("owner_type", None)
    changes.pop("owner", None)

    for attr, value in changes.items():
        setattr(campaign, attr, value)
    with transaction.atomic():
        campaign.full_clean()
        campaign.save()
    return campaign


def submit_campaign_for_approval(user, campaign: AdCampaign) -> AdCampaign:
    _assert_can_manage_campaign(user, campaign)
    if campaign.owner_type == AdCampaign.OwnerType.PLATFORM:
        raise CampaignStatusError("Platform campaigns do not require approval.")
    if campaign.status != AdCampaign.Status.DRAFT:
        raise CampaignStatusError("Only draft creator campaigns can be submitted for approval.")
    campaign.status = AdCampaign.Status.PENDING_APPROVAL
    campaign.save(update_fields=["status", "updated_at"])
    return campaign


def approve_campaign(user, campaign: AdCampaign) -> AdCampaign:
    if not _is_admin(user):
        raise PermissionError("Only platform administrators can approve campaigns.")
    if campaign.owner_type == AdCampaign.OwnerType.CREATOR:
        if campaign.owner_id == user.id:
            raise PermissionError("Creators cannot approve their own campaigns.")
    if campaign.status != AdCampaign.Status.PENDING_APPROVAL:
        raise CampaignStatusError("Only pending-approval campaigns can be approved.")
    campaign.status = AdCampaign.Status.ACTIVE
    campaign.save(update_fields=["status", "updated_at"])
    return campaign


def reject_campaign(user, campaign: AdCampaign) -> AdCampaign:
    if not _is_admin(user):
        raise PermissionError("Only platform administrators can reject campaigns.")
    if campaign.status != AdCampaign.Status.PENDING_APPROVAL:
        raise CampaignStatusError("Only pending-approval campaigns can be rejected.")
    campaign.status = AdCampaign.Status.REJECTED
    campaign.save(update_fields=["status", "updated_at"])
    return campaign


def pause_campaign(user, campaign: AdCampaign) -> AdCampaign:
    _assert_can_manage_campaign(user, campaign)
    if campaign.status != AdCampaign.Status.ACTIVE:
        raise CampaignStatusError("Only active campaigns can be paused.")
    campaign.status = AdCampaign.Status.PAUSED
    campaign.save(update_fields=["status", "updated_at"])
    return campaign


def activate_campaign(user, campaign: AdCampaign) -> AdCampaign:
    _assert_can_manage_campaign(user, campaign)
    if campaign.status not in (AdCampaign.Status.PAUSED, AdCampaign.Status.DRAFT):
        raise CampaignStatusError("Campaign cannot be activated from its current state.")
    if campaign.owner_type == AdCampaign.OwnerType.CREATOR and campaign.status == AdCampaign.Status.DRAFT:
        raise CampaignStatusError("Creator campaigns must be approved before activation.")
    if not campaign.is_active_and_approved():
        raise CampaignStatusError("Campaign is outside its scheduling window or not eligible.")
    campaign.status = AdCampaign.Status.ACTIVE
    campaign.save(update_fields=["status", "updated_at"])
    return campaign


# ── Creative management ──────────────────────────────────────────────────────

def create_creative(user, campaign: AdCampaign, **fields) -> AdCreative:
    _assert_can_manage_campaign(user, campaign)
    creative = AdCreative(campaign=campaign, **fields)
    with transaction.atomic():
        creative.full_clean()
        creative.save()
    return creative


def update_creative(user, creative: AdCreative, **changes) -> AdCreative:
    _assert_can_manage_campaign(user, creative.campaign)
    for attr, value in changes.items():
        setattr(creative, attr, value)
    with transaction.atomic():
        creative.full_clean()
        creative.save()
    return creative


# ── Campaign eligibility ─────────────────────────────────────────────────────

def validate_campaign_eligibility(campaign: AdCampaign, now=None) -> bool:
    return campaign.is_active_and_approved(now=now)


# ── Game ad break configuration ──────────────────────────────────────────────

def _assert_can_manage_game_ads(user, game: Game):
    if game.created_by_id != user.id and user.role != Role.ADMIN:
        raise PermissionError("You do not have permission to configure ads for this game.")


def configure_game_ad_break(
    user,
    game: Game,
    *,
    after_round_id: UUID,
    campaign_id: UUID,
    enabled: bool = True,
    max_ads: int = 1,
    max_duration_seconds: int = 30,
    skip_after_seconds: int = 5,
) -> GameAdBreak:
    _assert_can_manage_game_ads(user, game)

    round_obj = get_object_or_404(Round, id=after_round_id, game=game)
    campaign = get_object_or_404(AdCampaign, id=campaign_id)

    if not validate_campaign_eligibility(campaign):
        raise AdError("Campaign is not active and within its scheduling window.")

    # Creators may only use platform campaigns or their own approved campaigns.
    if user.role != Role.ADMIN and campaign.owner_type == AdCampaign.OwnerType.CREATOR:
        if campaign.owner_id != user.id:
            raise PermissionError("You can only use your own approved campaigns.")

    ad_break = GameAdBreak(
        game=game,
        after_round=round_obj,
        campaign=campaign,
        enabled=enabled,
        max_ads=max_ads,
        max_duration_seconds=max_duration_seconds,
        skip_after_seconds=skip_after_seconds,
    )
    with transaction.atomic():
        ad_break.full_clean()
        ad_break.save()
    return ad_break


def update_game_ad_break(user, game: Game, ad_break: GameAdBreak, **changes) -> GameAdBreak:
    _assert_can_manage_game_ads(user, game)

    if "after_round_id" in changes:
        round_id = changes.pop("after_round_id")
        ad_break.after_round = get_object_or_404(Round, id=round_id, game=game)

    if "campaign_id" in changes:
        campaign_id = changes.pop("campaign_id")
        campaign = get_object_or_404(AdCampaign, id=campaign_id)
        if not validate_campaign_eligibility(campaign):
            raise AdError("Campaign is not active and within its scheduling window.")
        if user.role != Role.ADMIN and campaign.owner_type == AdCampaign.OwnerType.CREATOR and campaign.owner_id != user.id:
            raise PermissionError("You can only use your own approved campaigns.")
        ad_break.campaign = campaign

    for attr, value in changes.items():
        setattr(ad_break, attr, value)

    with transaction.atomic():
        ad_break.full_clean()
        ad_break.save()
    return ad_break


# ── Eligible creative resolution ─────────────────────────────────────────────

def get_eligible_creatives(ad_break: GameAdBreak, now=None):
    if not ad_break.enabled:
        return AdCreative.objects.none()
    if not validate_campaign_eligibility(ad_break.campaign, now=now):
        return AdCreative.objects.none()
    return ad_break.campaign.creatives.filter(is_active=True).order_by("-created_at")


# ── Impression tracking ──────────────────────────────────────────────────────

_IMPRESSION_DEDUP_WINDOW_SECONDS = 5


def _validate_impression_context(creative: AdCreative, game: Game, player_id: UUID | None) -> GamePlayer | None:
    if not validate_campaign_eligibility(creative.campaign):
        raise AdError("Campaign is not active or is outside its scheduling window.")

    # The creative must be reachable through an enabled ad break on this game.
    if not GameAdBreak.objects.filter(
        game=game, campaign=creative.campaign, enabled=True
    ).exists():
        raise AdError("Creative is not configured for this game.")

    player = None
    if player_id is not None:
        player = get_object_or_404(GamePlayer, id=player_id, game=game)
    return player


def record_impression(
    user,
    creative: AdCreative,
    game: Game,
    player_id: UUID | None = None,
    viewed_duration_seconds: int = 0,
) -> AdImpression:
    player = _validate_impression_context(creative, game, player_id)

    # Idempotency: reuse a very recent impression for the same creative/game/player.
    if player is not None:
        cutoff = timezone.now() - timedelta(seconds=_IMPRESSION_DEDUP_WINDOW_SECONDS)
        recent = AdImpression.objects.filter(
            creative=creative,
            game=game,
            player=player,
            shown_at__gte=cutoff,
        ).first()
        if recent:
            return recent

    impression = AdImpression(
        creative=creative,
        game=game,
        player=player,
        viewed_duration_seconds=viewed_duration_seconds,
    )
    with transaction.atomic():
        impression.save()
    return impression


def record_ad_completion(user, impression: AdImpression) -> AdImpression:
    # Completion is allowed for the player who received the ad or any game manager.
    if impression.player and impression.player.user_id != user.id and impression.game.created_by_id != user.id and user.role != Role.ADMIN:
        raise PermissionError("You do not have permission to record this completion.")
    impression.completed = True
    impression.save(update_fields=["completed", "viewed_duration_seconds", "updated_at"])
    return impression


def record_ad_click(user, impression: AdImpression) -> AdImpression:
    if impression.player and impression.player.user_id != user.id and impression.game.created_by_id != user.id and user.role != Role.ADMIN:
        raise PermissionError("You do not have permission to record this click.")
    if not impression.clicked:
        impression.clicked = True
        impression.clicked_at = timezone.now()
        impression.save(update_fields=["clicked", "clicked_at", "updated_at"])
    return impression
