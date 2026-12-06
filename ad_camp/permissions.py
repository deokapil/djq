from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from accounts.models import Role
from ad_camp.models import AdCampaign, AdCreative, AdImpression, GameAdBreak
from games.models import Game


def is_admin(user) -> bool:
    return user.role == Role.ADMIN


def require_admin(request):
    if not is_admin(request.auth):
        raise HttpError(403, "Only platform administrators can perform this action.")


def get_visible_campaign_queryset(request):
    user = request.auth
    qs = AdCampaign.objects.all()
    if user.role != Role.ADMIN:
        qs = qs.filter(owner=user) | qs.filter(owner_type=AdCampaign.OwnerType.PLATFORM)
    return qs


def get_owned_campaign(request, campaign_id) -> AdCampaign:
    campaign = get_object_or_404(AdCampaign, id=campaign_id)
    if not campaign.can_be_managed_by(request.auth):
        raise HttpError(403, "You do not have permission to manage this campaign.")
    return campaign


def get_owned_creative(request, creative_id) -> AdCreative:
    creative = get_object_or_404(AdCreative.objects.select_related("campaign"), id=creative_id)
    if not creative.campaign.can_be_managed_by(request.auth):
        raise HttpError(403, "You do not have permission to manage this creative.")
    return creative


def get_game_or_404(game_id) -> Game:
    return get_object_or_404(Game, id=game_id)


def get_owned_game_ad_break(request, game_id, break_id) -> GameAdBreak:
    ad_break = get_object_or_404(
        GameAdBreak.objects.select_related("game", "after_round", "campaign"),
        id=break_id,
        game_id=game_id,
    )
    user = request.auth
    if ad_break.game.created_by_id != user.id and user.role != Role.ADMIN:
        raise HttpError(403, "You do not have permission to manage this game's ad breaks.")
    return ad_break
