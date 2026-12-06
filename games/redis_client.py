"""Lazy, optional Redis client. Never raises — callers must handle `None`."""
import logging

from django.conf import settings

logger = logging.getLogger('games')

_client = None
_attempted = False


def get_redis():
    """Return a shared redis client, or None if redis-py isn't installed or unconfigured."""
    global _client, _attempted
    if _client is not None:
        return _client
    if _attempted:
        return None
    _attempted = True

    redis_url = getattr(settings, 'REDIS_URL', '') or ''
    if not redis_url:
        logger.warning("REDIS_URL not configured — Redis writes are disabled.")
        return None

    try:
        import redis
    except ImportError:
        logger.warning("redis package not installed — Redis writes are disabled.")
        return None

    try:
        _client = redis.Redis.from_url(redis_url)
    except Exception as e:
        logger.error("Failed to construct Redis client: %s", e)
        return None

    return _client
