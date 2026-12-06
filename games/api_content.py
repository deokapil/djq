"""Rounds, questions, and prizes CRUD + reordering (host-only)."""
from typing import List
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from ninja import Router
from ninja.errors import HttpError

from accounts.auth import jwt_auth
from games import services
from games.models import GameStatus, Prize, Round, RoundQuestion
from games.permissions import get_owned_game, get_owned_round, get_owned_round_question
from games.schemas import (
    MessageOut,
    PrizeCreateIn,
    PrizeOut,
    PrizeUpdateIn,
    ReorderIn,
    RoundCreateIn,
    RoundOut,
    RoundQuestionAddIn,
    RoundQuestionOut,
    RoundUpdateIn,
)
from questions.permissions import get_owned_question

router = Router()


def _require_draft(game):
    if game.status != GameStatus.DRAFT:
        raise HttpError(409, "Game content can only be edited while in draft.")


# ── Rounds ───────────────────────────────────────────────────────────────────

@router.get('/{game_id}/rounds/', response=List[RoundOut], auth=jwt_auth, tags=["Rounds"])
def list_rounds(request, game_id: UUID):
    game = get_owned_game(request, game_id, prefetch_related=('rounds__round_questions__question__tags',))
    return game.rounds.all()


@router.post('/{game_id}/rounds/', response=RoundOut, auth=jwt_auth, tags=["Rounds"])
def create_round(request, game_id: UUID, payload: RoundCreateIn):
    game = get_owned_game(request, game_id)
    _require_draft(game)
    round_obj = Round(game=game, **payload.dict())
    try:
        with transaction.atomic():
            round_obj.full_clean()
            round_obj.save()
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    except IntegrityError:
        raise HttpError(400, "A round with this order already exists for this game.")
    return round_obj


# NOTE: django-ninja path converters are untyped strings, so this literal
# route must be registered before "/{round_id}/" below — otherwise the
# resolver matches that pattern first (capturing round_id="reorder") and
# returns 405 instead of routing here.

@router.post('/{game_id}/rounds/reorder/', response=MessageOut, auth=jwt_auth, tags=["Rounds"])
def reorder_rounds(request, game_id: UUID, payload: ReorderIn):
    game = get_owned_game(request, game_id)
    _require_draft(game)
    try:
        services.reorder(game.rounds.all(), payload.ordered_ids)
    except ValueError as e:
        raise HttpError(400, str(e))
    return {"detail": "Rounds reordered."}


@router.get('/{game_id}/rounds/{round_id}/', response=RoundOut, auth=jwt_auth, tags=["Rounds"])
def get_round(request, game_id: UUID, round_id: UUID):
    return get_owned_round(request, game_id, round_id)


@router.patch('/{game_id}/rounds/{round_id}/', response=RoundOut, auth=jwt_auth, tags=["Rounds"])
def update_round(request, game_id: UUID, round_id: UUID, payload: RoundUpdateIn):
    round_obj = get_owned_round(request, game_id, round_id)
    _require_draft(round_obj.game)
    for attr, value in payload.dict(exclude_unset=True).items():
        setattr(round_obj, attr, value)
    try:
        round_obj.full_clean()
        round_obj.save()
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    except IntegrityError:
        raise HttpError(400, "A round with this order already exists for this game.")
    return round_obj


@router.delete('/{game_id}/rounds/{round_id}/', response=MessageOut, auth=jwt_auth, tags=["Rounds"])
def delete_round(request, game_id: UUID, round_id: UUID):
    round_obj = get_owned_round(request, game_id, round_id)
    _require_draft(round_obj.game)
    round_obj.delete()
    return {"detail": "Round deleted."}


# ── Questions ────────────────────────────────────────────────────────────────
# Question content lives in the `questions` app and is reusable across games.
# These endpoints just manage the (round, question, order) links.

@router.get('/{game_id}/rounds/{round_id}/questions/', response=List[RoundQuestionOut], auth=jwt_auth, tags=["Questions"])
def list_round_questions(request, game_id: UUID, round_id: UUID):
    round_obj = get_owned_round(request, game_id, round_id)
    return round_obj.round_questions.select_related('question').prefetch_related('question__tags').all()


@router.post('/{game_id}/rounds/{round_id}/questions/', response=RoundQuestionOut, auth=jwt_auth, tags=["Questions"])
def add_round_question(request, game_id: UUID, round_id: UUID, payload: RoundQuestionAddIn):
    round_obj = get_owned_round(request, game_id, round_id)
    _require_draft(round_obj.game)
    question = get_owned_question(request, payload.question_id)
    link = RoundQuestion(round=round_obj, question=question, order=payload.order)
    try:
        with transaction.atomic():
            link.full_clean()
            link.save()
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    except IntegrityError:
        raise HttpError(400, "This order or question is already used in this round.")
    return link


# See NOTE above re: literal routes vs "/{round_question_id}/" ordering.

@router.post('/{game_id}/rounds/{round_id}/questions/reorder/', response=MessageOut, auth=jwt_auth, tags=["Questions"])
def reorder_questions(request, game_id: UUID, round_id: UUID, payload: ReorderIn):
    round_obj = get_owned_round(request, game_id, round_id)
    _require_draft(round_obj.game)
    try:
        services.reorder(round_obj.round_questions.all(), payload.ordered_ids)
    except ValueError as e:
        raise HttpError(400, str(e))
    return {"detail": "Questions reordered."}


@router.get('/{game_id}/rounds/{round_id}/questions/{round_question_id}/', response=RoundQuestionOut, auth=jwt_auth, tags=["Questions"])
def get_round_question(request, game_id: UUID, round_id: UUID, round_question_id: UUID):
    return get_owned_round_question(request, game_id, round_id, round_question_id)


@router.delete('/{game_id}/rounds/{round_id}/questions/{round_question_id}/', response=MessageOut, auth=jwt_auth, tags=["Questions"])
def remove_round_question(request, game_id: UUID, round_id: UUID, round_question_id: UUID):
    link = get_owned_round_question(request, game_id, round_id, round_question_id)
    _require_draft(link.round.game)
    link.delete()
    return {"detail": "Question removed from round."}


# ── Prizes ───────────────────────────────────────────────────────────────────

@router.get('/{game_id}/prizes/', response=List[PrizeOut], auth=jwt_auth, tags=["Prizes"])
def list_prizes(request, game_id: UUID):
    game = get_owned_game(request, game_id, prefetch_related=('prizes',))
    return game.prizes.all()


@router.post('/{game_id}/prizes/', response=PrizeOut, auth=jwt_auth, tags=["Prizes"])
def create_prize(request, game_id: UUID, payload: PrizeCreateIn):
    game = get_owned_game(request, game_id)
    _require_draft(game)
    try:
        services.validate_prize_ranks(game, extra_rank=payload.rank)
    except ValueError as e:
        raise HttpError(400, str(e))
    prize = Prize(game=game, **payload.dict())
    try:
        prize.full_clean()
        prize.save()
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    except IntegrityError:
        raise HttpError(400, "A prize with this rank already exists for this game.")
    return prize


@router.patch('/{game_id}/prizes/{prize_id}/', response=PrizeOut, auth=jwt_auth, tags=["Prizes"])
def update_prize(request, game_id: UUID, prize_id: UUID, payload: PrizeUpdateIn):
    game = get_owned_game(request, game_id)
    _require_draft(game)
    prize = _get_prize_or_404(game, prize_id)
    changes = payload.dict(exclude_unset=True)
    if 'rank' in changes:
        try:
            services.validate_prize_ranks(game, extra_rank=changes['rank'], exclude_id=prize.id)
        except ValueError as e:
            raise HttpError(400, str(e))
    for attr, value in changes.items():
        setattr(prize, attr, value)
    try:
        prize.full_clean()
        prize.save()
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    except IntegrityError:
        raise HttpError(400, "A prize with this rank already exists for this game.")
    return prize


@router.delete('/{game_id}/prizes/{prize_id}/', response=MessageOut, auth=jwt_auth, tags=["Prizes"])
def delete_prize(request, game_id: UUID, prize_id: UUID):
    game = get_owned_game(request, game_id)
    _require_draft(game)
    prize = _get_prize_or_404(game, prize_id)
    prize.delete()
    services.recompact_prize_ranks(game)
    return {"detail": "Prize deleted."}


def _get_prize_or_404(game, prize_id):
    from django.shortcuts import get_object_or_404
    return get_object_or_404(Prize, id=prize_id, game=game)
