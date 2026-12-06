"""Business logic for game authoring, validation, and the Redis publish contract."""
import json
import logging

from django.conf import settings
from django.utils import timezone

from games.models import Game, GamePlayer, GameStatus, Prize
from games.redis_client import get_redis
from games.tasks import enqueue_publish_retry

logger = logging.getLogger('games')


class ConflictError(Exception):
    """Raised for 409-worthy state conflicts (as opposed to plain validation errors)."""


# ── Startability ──────────────────────────────────────────────────────────────

def validate_game_startable(game: Game):
    rounds = list(game.rounds.prefetch_related('round_questions').all())
    if not rounds:
        raise ConflictError("Game must have at least one round to start.")
    for round_obj in rounds:
        actual = round_obj.round_questions.count()
        if actual == 0 or actual != round_obj.question_count:
            raise ConflictError(
                f"Round '{round_obj.name}' expects {round_obj.question_count} question(s) "
                f"but has {actual}."
            )


# ── Prize ranks ────────────────────────────────────────────────────────────────

def validate_prize_ranks(game: Game, *, extra_rank: int | None = None, exclude_id=None):
    """Ranks must be unique and contiguous starting at 1, given the pending change."""
    qs = game.prizes.all()
    if exclude_id is not None:
        qs = qs.exclude(id=exclude_id)
    ranks = sorted(qs.values_list('rank', flat=True))
    if extra_rank is not None:
        ranks = sorted(ranks + [extra_rank])
    expected = list(range(1, len(ranks) + 1))
    if ranks != expected:
        raise ValueError("Prize ranks must be unique and contiguous starting at 1.")


def recompact_prize_ranks(game: Game) -> None:
    """Reassign 1..N by current rank order. Used after a delete to preserve contiguity."""
    prizes = list(game.prizes.order_by('rank'))
    offset = len(prizes) + 1000
    for i, prize in enumerate(prizes):
        prize.rank = offset + i
        prize.save(update_fields=['rank'])
    for i, prize in enumerate(prizes):
        prize.rank = i + 1
        prize.save(update_fields=['rank'])


# ── Redis write contract ────────────────────────────────────────────────────────

def build_game_definition(game: Game) -> dict:
    """Pure function: builds the exact payload the Rust engine expects. No I/O."""
    from ad_camp.models import GameAdBreak
    from ad_camp.services import get_eligible_creatives

    ad_breaks_qs = game.ad_breaks.select_related('after_round', 'campaign').prefetch_related('campaign__creatives')

    ad_breaks_payload = []
    for ab in ad_breaks_qs.order_by('after_round__order'):
        creatives = get_eligible_creatives(ab)
        ads = [
            {
                "campaign_id": str(ab.campaign_id),
                "creative_id": str(c.id),
                "media_type": c.media_type,
                "media_url": c.media_url,
                "headline": c.headline,
                "duration_seconds": c.duration_seconds,
                "click_url": c.click_url,
            }
            for c in creatives[: ab.max_ads]
        ]
        ad_breaks_payload.append({
            "id": str(ab.id),
            "after_round": str(ab.after_round_id),
            "max_ads": ab.max_ads,
            "max_duration_seconds": ab.max_duration_seconds,
            "skip_after_seconds": ab.skip_after_seconds,
            "ads": ads,
        })

    return {
        "game_id": str(game.id),
        "title": game.title,
        "max_players": game.max_players,
        "rounds": [
            {
                "profile_id": str(r.id),
                "order": r.order,
                "profile_type": r.profile_type,
                "name": r.name,
                "question_count": r.question_count,
                "time_per_question_ms": r.time_per_question_ms,
                "mid_leaderboard": r.mid_leaderboard,
                "scoring": r.scoring_config,
                "questions": [
                    {
                        "question_id": str(rq.question.id),
                        "order": rq.order,
                        "body": rq.question.body,
                        "media_url": rq.question.media_url,
                        "media_type": rq.question.media_type,
                        "options": rq.question.options,
                        "correct_index": rq.question.correct_index,
                        "correct_value": rq.question.correct_value,
                        "hints": rq.question.hints,
                        "explanation": rq.question.explanation,
                    }
                    for rq in r.round_questions.select_related('question').order_by('order')
                ],
            }
            for r in game.rounds.order_by('order')
        ],
        "prizes": [
            {
                "rank": p.rank,
                "label": p.label,
                "value_display": p.value_display,
                "claim_url": p.claim_url,
            }
            for p in game.prizes.order_by('rank')
        ],
        "ad_breaks": ad_breaks_payload,
    }


def publish_game_definition(game: Game) -> bool:
    """Write the resolved definition + GAME_READY control message to Redis.

    Never raises: a Redis failure is logged and a retry is enqueued, but the
    caller (the /start/ endpoint) must still be able to return 200.
    Django must NEVER write game:{id}:state — that channel belongs to Rust.
    """
    definition = build_game_definition(game)
    client = get_redis()
    if client is None:
        logger.error("Redis unavailable — cannot publish definition for game %s.", game.id)
        enqueue_publish_retry(game.id)
        return False

    ttl = getattr(settings, 'REDIS_DEFINITION_TTL_SECONDS', 172800)
    try:
        client.set(game.definition_key, json.dumps(definition), ex=ttl)
        client.publish(game.control_channel, json.dumps({"type": "GAME_READY"}))
        return True
    except Exception as e:
        logger.error("Redis publish failed for game %s: %s", game.id, e)
        enqueue_publish_retry(game.id)
        return False


# ── Joining ──────────────────────────────────────────────────────────────────

def join_game(user, join_code: str) -> GamePlayer:
    try:
        game = Game.objects.get(join_code=join_code)
    except Game.DoesNotExist:
        raise ValueError("Invalid join code.")

    late_window = getattr(settings, 'LATE_JOIN_WINDOW_SECONDS', 60)
    if not game.can_join(late_join_window_seconds=late_window):
        raise ConflictError("This game is not currently accepting players.")

    if GamePlayer.objects.filter(game=game, user=user).exists():
        raise ConflictError("You have already joined this game.")

    return GamePlayer.objects.create(game=game, user=user)


# ── Reordering ───────────────────────────────────────────────────────────────

def reorder(queryset, ordered_ids: list) -> None:
    """Bulk-apply a new `order` based on position in `ordered_ids`.

    Uses a temporary offset pass to avoid unique(order) collisions mid-update.
    """
    items = {str(obj.id): obj for obj in queryset}
    ids = [str(i) for i in ordered_ids]
    if set(ids) != set(items.keys()):
        raise ValueError("ordered_ids must exactly match the existing item set.")

    offset = len(ids) + 1000
    for i, item_id in enumerate(ids):
        obj = items[item_id]
        obj.order = offset + i
        obj.save(update_fields=['order'])
    for i, item_id in enumerate(ids):
        obj = items[item_id]
        obj.order = i
        obj.save(update_fields=['order'])
