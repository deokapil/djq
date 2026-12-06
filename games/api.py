"""Game lifecycle: create, publish, start, end, join, players, session, leaderboard."""
import logging
from typing import List
from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router
from ninja.errors import HttpError

from accounts.auth import jwt_auth
from accounts.models import Role
from games import services
from games.models import Game, GamePlayer, GameSession, GameStatus
from games.permissions import get_owned_game
from games.schemas import (
    GameCreateIn,
    GameDetailOut,
    GameOut,
    GameUpdateIn,
    JoinIn,
    LeaderboardOut,
    MessageOut,
    PlayerOut,
    SessionOut,
)
from games.throttling import IPRateThrottle

logger = logging.getLogger('games')
router = Router()

JOIN_THROTTLE = IPRateThrottle(rate='10/m')


# ── Create / read / update ──────────────────────────────────────────────────

@router.post('/', response=GameOut, auth=jwt_auth, summary="Create a game")
def create_game(request, payload: GameCreateIn):
    game = Game.objects.create(
        title=payload.title,
        description=payload.description,
        max_players=payload.max_players,
        created_by=request.auth,
    )
    return game


# NOTE: django-ninja's path converters are untyped strings, so a literal route
# like "/join/" must be registered before any "/{game_id}/" route it could be
# mistaken for — otherwise Django's URL resolver matches the parameterized
# pattern first (capturing game_id="join") and returns 405 instead of routing
# here.

@router.post('/join/', response=PlayerOut, auth=jwt_auth, throttle=JOIN_THROTTLE, summary="Player joins by join_code")
def join_game(request, payload: JoinIn):
    try:
        player = services.join_game(request.auth, payload.join_code)
    except services.ConflictError as e:
        raise HttpError(409, str(e))
    except ValueError as e:
        raise HttpError(400, str(e))
    return player


@router.get('/{game_id}/', response=GameDetailOut, auth=jwt_auth, summary="Get game detail")
def get_game(request, game_id: UUID):
    game = get_owned_game(
        request, game_id,
        select_related=('created_by',),
        prefetch_related=('rounds__round_questions',),
    )
    return game


@router.patch('/{game_id}/', response=GameOut, auth=jwt_auth, summary="Update a draft game")
def update_game(request, game_id: UUID, payload: GameUpdateIn):
    game = get_owned_game(request, game_id)
    if game.status != GameStatus.DRAFT:
        raise HttpError(409, "Only draft games can be updated.")
    for attr, value in payload.dict(exclude_unset=True).items():
        setattr(game, attr, value)
    game.save()
    return game


# ── Lifecycle transitions ────────────────────────────────────────────────────

@router.post('/{game_id}/publish/', response=GameOut, auth=jwt_auth, summary="Draft -> scheduled")
def publish_game(request, game_id: UUID):
    game = get_owned_game(request, game_id)
    if game.status != GameStatus.DRAFT:
        raise HttpError(409, "Only draft games can be published.")
    try:
        services.validate_game_startable(game)
    except services.ConflictError as e:
        raise HttpError(409, str(e))
    game.status = GameStatus.SCHEDULED
    game.scheduled_at = game.scheduled_at or timezone.now()
    game.save(update_fields=['status', 'scheduled_at', 'updated_at'])
    return game


@router.post('/{game_id}/start/', response=GameOut, auth=jwt_auth, summary="Scheduled -> live, publish to Redis")
def start_game(request, game_id: UUID):
    game = get_owned_game(request, game_id, prefetch_related=('rounds__round_questions__question', 'prizes'))
    if game.status != GameStatus.SCHEDULED:
        raise HttpError(409, "Only scheduled games can be started.")
    try:
        services.validate_game_startable(game)
    except services.ConflictError as e:
        raise HttpError(409, str(e))

    game.status = GameStatus.LIVE
    game.started_at = timezone.now()
    game.save(update_fields=['status', 'started_at', 'updated_at'])
    GameSession.objects.get_or_create(game=game)

    services.publish_game_definition(game)  # failure is logged + retried, never blocks the response
    return game


@router.post('/{game_id}/end/', response=GameOut, auth=jwt_auth, summary="Force-end a live game")
def end_game(request, game_id: UUID):
    game = get_owned_game(request, game_id)
    if game.status != GameStatus.LIVE:
        raise HttpError(409, "Only live games can be ended.")
    game.status = GameStatus.ENDED
    game.ended_at = timezone.now()
    game.save(update_fields=['status', 'ended_at', 'updated_at'])
    GameSession.objects.filter(game=game).update(completed_at=game.ended_at)
    return game


# ── Players ──────────────────────────────────────────────────────────────────

@router.get('/{game_id}/players/', response=List[PlayerOut], auth=jwt_auth, summary="List joined players")
def list_players(request, game_id: UUID):
    game = get_owned_game(request, game_id)
    return game.players.select_related('user').all()


# ── Session / leaderboard ────────────────────────────────────────────────────

@router.get('/{game_id}/session/', response=SessionOut, auth=jwt_auth, summary="Session stats")
def get_session(request, game_id: UUID):
    game = get_owned_game(request, game_id)
    session = get_object_or_404(GameSession, game=game)
    return SessionOut(
        game_id=game.id,
        status=game.status,
        player_count=session.player_count,
        peak_player_count=session.peak_player_count,
        completed_at=session.completed_at,
    )


@router.get('/{game_id}/leaderboard/', response=LeaderboardOut, auth=jwt_auth, summary="Final leaderboard")
def get_leaderboard(request, game_id: UUID):
    game = get_owned_game(request, game_id)
    if game.status != GameStatus.ENDED:
        raise HttpError(409, "Leaderboard is only available after the game has ended.")
    session = get_object_or_404(GameSession, game=game)
    return LeaderboardOut(game_id=game.id, final_leaderboard=session.final_leaderboard)
