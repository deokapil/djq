from typing import List
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from ninja import Router, Query
from ninja.errors import HttpError

from accounts.auth import jwt_auth
from accounts.models import Role
from accounts.schemas import MessageOut
from ad_camp.models import AdCampaign, AdCreative, AdImpression
from ad_camp.permissions import (
    get_game_or_404,
    get_owned_campaign,
    get_owned_creative,
    get_owned_game_ad_break,
    get_visible_campaign_queryset,
    is_admin,
    require_admin,
)
from ad_camp.schemas import (
    AdImpressionCreate,
    AdImpressionOut,
    AdPreviewOut,
    CampaignCreate,
    CampaignListFilters,
    CampaignOut,
    CampaignUpdate,
    CreativeCreate,
    CreativeOut,
    CreativeUpdate,
    GameAdBreakCreate,
    GameAdBreakOut,
    GameAdBreakUpdate,
)
from ad_camp import services
from games.models import Game

router = Router()
game_breaks_router = Router()


def _handle_validation_error(e: DjangoValidationError):
    raise HttpError(422, str(e))


def _handle_service_error(e: services.AdError):
    if isinstance(e, services.PermissionError):
        raise HttpError(403, str(e))
    raise HttpError(400, str(e))


# ── Campaigns ────────────────────────────────────────────────────────────────

@router.get('/campaigns/', response=List[CampaignOut], auth=jwt_auth, summary="List campaigns")
def list_campaigns(request, filters: CampaignListFilters = Query(...)):
    qs = get_visible_campaign_queryset(request)
    if filters.owner_type:
        qs = qs.filter(owner_type=filters.owner_type)
    if filters.status:
        qs = qs.filter(status=filters.status)
    if filters.advertiser_name:
        qs = qs.filter(advertiser_name__icontains=filters.advertiser_name)
    if filters.search:
        qs = qs.filter(name__icontains=filters.search)
    return qs.select_related('owner')


@router.post('/campaigns/', response=CampaignOut, auth=jwt_auth, summary="Create campaign")
def create_campaign(request, payload: CampaignCreate):
    if request.auth.role not in (Role.ADMIN, Role.HOST):
        raise HttpError(403, "Only hosts or admins can create campaigns.")
    try:
        campaign = services.create_campaign(
            request.auth,
            owner_type=payload.owner_type,
            name=payload.name,
            advertiser_name=payload.advertiser_name,
            description=payload.description,
            status=payload.status,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            budget=payload.budget,
            impression_limit=payload.impression_limit,
        )
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    except services.AdError as e:
        raise HttpError(400, str(e))
    except DjangoValidationError as e:
        _handle_validation_error(e)
    return campaign


@router.get('/campaigns/{campaign_id}/', response=CampaignOut, auth=jwt_auth, summary="Get campaign")
def get_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    return campaign


@router.patch('/campaigns/{campaign_id}/', response=CampaignOut, auth=jwt_auth, summary="Update campaign")
def update_campaign(request, campaign_id: UUID, payload: CampaignUpdate):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.update_campaign(request.auth, campaign, **payload.dict(exclude_unset=True))
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    except DjangoValidationError as e:
        _handle_validation_error(e)
    return campaign


@router.delete('/campaigns/{campaign_id}/', response=MessageOut, auth=jwt_auth, summary="Delete campaign")
def delete_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    campaign.delete()
    return {"detail": "Campaign deleted."}


@router.post('/campaigns/{campaign_id}/submit/', response=CampaignOut, auth=jwt_auth, summary="Submit creator campaign for approval")
def submit_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.submit_campaign_for_approval(request.auth, campaign)
    except services.AdError as e:
        _handle_service_error(e)
    return campaign


@router.post('/campaigns/{campaign_id}/approve/', response=CampaignOut, auth=jwt_auth, summary="Approve campaign")
def approve_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.approve_campaign(request.auth, campaign)
    except services.AdError as e:
        _handle_service_error(e)
    return campaign


@router.post('/campaigns/{campaign_id}/reject/', response=CampaignOut, auth=jwt_auth, summary="Reject campaign")
def reject_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.reject_campaign(request.auth, campaign)
    except services.AdError as e:
        _handle_service_error(e)
    return campaign


@router.post('/campaigns/{campaign_id}/pause/', response=CampaignOut, auth=jwt_auth, summary="Pause campaign")
def pause_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.pause_campaign(request.auth, campaign)
    except services.AdError as e:
        _handle_service_error(e)
    return campaign


@router.post('/campaigns/{campaign_id}/activate/', response=CampaignOut, auth=jwt_auth, summary="Activate campaign")
def activate_campaign(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        campaign = services.activate_campaign(request.auth, campaign)
    except services.AdError as e:
        _handle_service_error(e)
    return campaign


# ── Creatives ────────────────────────────────────────────────────────────────

@router.get('/campaigns/{campaign_id}/creatives/', response=List[CreativeOut], auth=jwt_auth, summary="List campaign creatives")
def list_creatives(request, campaign_id: UUID):
    campaign = get_owned_campaign(request, campaign_id)
    return campaign.creatives.all()


@router.post('/campaigns/{campaign_id}/creatives/', response=CreativeOut, auth=jwt_auth, summary="Create creative")
def create_creative(request, campaign_id: UUID, payload: CreativeCreate):
    campaign = get_owned_campaign(request, campaign_id)
    try:
        creative = services.create_creative(request.auth, campaign, **payload.dict())
    except DjangoValidationError as e:
        _handle_validation_error(e)
    return creative


@router.get('/creatives/{creative_id}/', response=CreativeOut, auth=jwt_auth, summary="Get creative")
def get_creative(request, creative_id: UUID):
    return get_owned_creative(request, creative_id)


@router.patch('/creatives/{creative_id}/', response=CreativeOut, auth=jwt_auth, summary="Update creative")
def update_creative(request, creative_id: UUID, payload: CreativeUpdate):
    creative = get_owned_creative(request, creative_id)
    try:
        creative = services.update_creative(request.auth, creative, **payload.dict(exclude_unset=True))
    except DjangoValidationError as e:
        _handle_validation_error(e)
    return creative


@router.delete('/creatives/{creative_id}/', response=MessageOut, auth=jwt_auth, summary="Delete creative")
def delete_creative(request, creative_id: UUID):
    creative = get_owned_creative(request, creative_id)
    creative.delete()
    return {"detail": "Creative deleted."}


@router.post('/creatives/{creative_id}/activate/', response=CreativeOut, auth=jwt_auth, summary="Activate creative")
def activate_creative(request, creative_id: UUID):
    creative = get_owned_creative(request, creative_id)
    creative.is_active = True
    creative.save(update_fields=['is_active', 'updated_at'])
    return creative


@router.post('/creatives/{creative_id}/deactivate/', response=CreativeOut, auth=jwt_auth, summary="Deactivate creative")
def deactivate_creative(request, creative_id: UUID):
    creative = get_owned_creative(request, creative_id)
    creative.is_active = False
    creative.save(update_fields=['is_active', 'updated_at'])
    return creative


# ── Game ad breaks (mounted under /games/) ───────────────────────────────────

@game_breaks_router.get('/{game_id}/ad-breaks/', response=List[GameAdBreakOut], auth=jwt_auth, summary="List game ad breaks")
def list_game_ad_breaks(request, game_id: UUID):
    game = get_game_or_404(game_id)
    if game.created_by_id != request.auth.id and not is_admin(request.auth):
        raise HttpError(403, "You do not have permission to view this game's ad breaks.")
    return game.ad_breaks.select_related('after_round', 'campaign').all()


@game_breaks_router.post('/{game_id}/ad-breaks/', response=GameAdBreakOut, auth=jwt_auth, summary="Configure ad break")
def create_game_ad_break(request, game_id: UUID, payload: GameAdBreakCreate):
    game = get_game_or_404(game_id)
    try:
        ad_break = services.configure_game_ad_break(
            request.auth,
            game,
            after_round_id=payload.after_round_id,
            campaign_id=payload.campaign_id,
            enabled=payload.enabled,
            max_ads=payload.max_ads,
            max_duration_seconds=payload.max_duration_seconds,
            skip_after_seconds=payload.skip_after_seconds,
        )
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    except services.AdError as e:
        raise HttpError(400, str(e))
    except DjangoValidationError as e:
        _handle_validation_error(e)
    except IntegrityError:
        raise HttpError(400, "An ad break already exists for this round.")
    return ad_break


@game_breaks_router.get('/{game_id}/ad-breaks/{break_id}', response=GameAdBreakOut, auth=jwt_auth, summary="Get ad break")
def get_game_ad_break(request, game_id: UUID, break_id: UUID):
    return get_owned_game_ad_break(request, game_id, break_id)


@game_breaks_router.patch('/{game_id}/ad-breaks/{break_id}', response=GameAdBreakOut, auth=jwt_auth, summary="Update ad break")
def update_game_ad_break(request, game_id: UUID, break_id: UUID, payload: GameAdBreakUpdate):
    ad_break = get_owned_game_ad_break(request, game_id, break_id)
    try:
        ad_break = services.update_game_ad_break(
            request.auth, ad_break.game, ad_break, **payload.dict(exclude_unset=True)
        )
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    except services.AdError as e:
        raise HttpError(400, str(e))
    except DjangoValidationError as e:
        _handle_validation_error(e)
    return ad_break


@game_breaks_router.delete('/{game_id}/ad-breaks/{break_id}', response=MessageOut, auth=jwt_auth, summary="Delete ad break")
def delete_game_ad_break(request, game_id: UUID, break_id: UUID):
    ad_break = get_owned_game_ad_break(request, game_id, break_id)
    ad_break.delete()
    return {"detail": "Ad break deleted."}


@game_breaks_router.post('/{game_id}/ad-breaks/{break_id}/enable', response=GameAdBreakOut, auth=jwt_auth, summary="Enable ad break")
def enable_game_ad_break(request, game_id: UUID, break_id: UUID):
    ad_break = get_owned_game_ad_break(request, game_id, break_id)
    ad_break.enabled = True
    ad_break.save(update_fields=['enabled', 'updated_at'])
    return ad_break


@game_breaks_router.post('/{game_id}/ad-breaks/{break_id}/disable', response=GameAdBreakOut, auth=jwt_auth, summary="Disable ad break")
def disable_game_ad_break(request, game_id: UUID, break_id: UUID):
    ad_break = get_owned_game_ad_break(request, game_id, break_id)
    ad_break.enabled = False
    ad_break.save(update_fields=['enabled', 'updated_at'])
    return ad_break


@game_breaks_router.get('/{game_id}/ad-breaks/{break_id}/preview', response=List[AdPreviewOut], auth=jwt_auth, summary="Preview eligible creatives")
def preview_ad_break(request, game_id: UUID, break_id: UUID):
    ad_break = get_owned_game_ad_break(request, game_id, break_id)
    creatives = services.get_eligible_creatives(ad_break)
    return [
        AdPreviewOut(
            campaign_id=ad_break.campaign_id,
            campaign_name=ad_break.campaign.name,
            creative_id=creative.id,
            headline=creative.headline,
            description=creative.description,
            media_type=creative.media_type,
            media_url=creative.media_url or None,
            click_url=creative.click_url or None,
            duration_seconds=creative.duration_seconds,
        )
        for creative in creatives
    ]


# ── Impressions ──────────────────────────────────────────────────────────────

@router.post('/impressions/', response=AdImpressionOut, auth=jwt_auth, summary="Record impression")
def create_impression(request, payload: AdImpressionCreate):
    creative = get_object_or_404(AdCreative, id=payload.creative_id)
    game = get_object_or_404(Game, id=payload.game_id)
    try:
        impression = services.record_impression(
            request.auth,
            creative,
            game,
            player_id=payload.player_id,
            viewed_duration_seconds=payload.viewed_duration_seconds,
        )
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    except services.AdError as e:
        raise HttpError(400, str(e))
    return impression


@router.post('/impressions/{impression_id}/complete/', response=AdImpressionOut, auth=jwt_auth, summary="Record completion")
def complete_impression(request, impression_id: UUID):
    impression = get_object_or_404(AdImpression, id=impression_id)
    try:
        impression = services.record_ad_completion(request.auth, impression)
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    return impression


@router.post('/impressions/{impression_id}/click/', response=AdImpressionOut, auth=jwt_auth, summary="Record click")
def click_impression(request, impression_id: UUID):
    impression = get_object_or_404(AdImpression, id=impression_id)
    try:
        impression = services.record_ad_click(request.auth, impression)
    except services.PermissionError as e:
        raise HttpError(403, str(e))
    return impression
