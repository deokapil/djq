"""Ownership checks: hosts manage their own games, admins manage all."""
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from accounts.models import Role
from games.models import Game, Round, RoundQuestion


def _assert_can_manage(request, game: Game):
    user = request.auth
    if game.created_by_id != user.id and user.role != Role.ADMIN:
        raise HttpError(403, "You do not have permission to manage this game.")


def get_owned_game(request, game_id, *, select_related=(), prefetch_related=()) -> Game:
    qs = Game.objects.all()
    if select_related:
        qs = qs.select_related(*select_related)
    if prefetch_related:
        qs = qs.prefetch_related(*prefetch_related)
    game = get_object_or_404(qs, id=game_id)
    _assert_can_manage(request, game)
    return game


def get_owned_round(request, game_id, round_id) -> Round:
    round_obj = get_object_or_404(Round.objects.select_related('game'), id=round_id, game_id=game_id)
    _assert_can_manage(request, round_obj.game)
    return round_obj


def get_owned_round_question(request, game_id, round_id, round_question_id) -> RoundQuestion:
    link = get_object_or_404(
        RoundQuestion.objects.select_related('round__game', 'question').prefetch_related('question__tags'),
        id=round_question_id,
        round_id=round_id,
        round__game_id=game_id,
    )
    _assert_can_manage(request, link.round.game)
    return link
