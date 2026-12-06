"""Celery tasks, with a synchronous fallback when Celery/broker aren't configured.

The Redis write on `/games/{id}/start/` must never fail the HTTP response. If the
initial publish fails, we enqueue a retry here rather than raising.
"""
import logging

from django.conf import settings

logger = logging.getLogger('games')

try:
    from celery import shared_task
    _HAS_CELERY = True
except ImportError:
    _HAS_CELERY = False

    def shared_task(func=None, **_kwargs):
        """No-op decorator: runs synchronously and exposes a `.delay()` shim."""
        def decorator(f):
            f.delay = f
            f.apply_async = lambda args=(), kwargs=None, **_: f(*args, **(kwargs or {}))
            return f
        return decorator(func) if func else decorator


@shared_task
def publish_game_definition_task(game_id: str):
    from games.models import Game
    from games.services import publish_game_definition

    try:
        game = Game.objects.get(id=game_id)
    except Game.DoesNotExist:
        logger.error("publish_game_definition_task: game %s not found", game_id)
        return False
    return publish_game_definition(game)


def enqueue_publish_retry(game_id: str):
    """Best-effort retry dispatch. Never contacts a broker unless one is configured."""
    game_id = str(game_id)
    broker_configured = bool(getattr(settings, 'CELERY_BROKER_URL', ''))
    if _HAS_CELERY and getattr(settings, 'CELERY_ENABLED', False) and broker_configured:
        publish_game_definition_task.delay(game_id)
        logger.info("Enqueued Redis publish retry for game %s via Celery.", game_id)
    else:
        logger.error(
            "Redis publish failed for game %s and no Celery broker is configured — "
            "manual retry required.",
            game_id,
        )
