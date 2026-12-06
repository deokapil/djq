"""Callback endpoints for the Rust engine. HMAC-signed, not JWT-authed."""
from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router

from games.models import Game, GameSession, GameStatus
from games.schemas import MessageOut, SessionEndedIn
from games.security import verify_engine_signature

router = Router()


@router.post('/games/{game_id}/session-ended/', response=MessageOut, summary="Rust engine session-ended callback")
def session_ended(request, game_id: UUID, payload: SessionEndedIn):
    verify_engine_signature(request)

    game = get_object_or_404(Game, id=game_id)
    now = timezone.now()

    session, _ = GameSession.objects.get_or_create(game=game)
    session.player_count = payload.player_count
    session.peak_player_count = max(payload.peak_player_count, session.peak_player_count)
    session.final_leaderboard = payload.final_leaderboard
    session.completed_at = now
    session.save()

    if game.status != GameStatus.ENDED:
        game.status = GameStatus.ENDED
        game.ended_at = now
        game.save(update_fields=['status', 'ended_at', 'updated_at'])

    return {"detail": "Session recorded."}
