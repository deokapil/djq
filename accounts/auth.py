"""JWT auth helpers and django-ninja security class."""
import logging
from datetime import timedelta, timezone as dt_tz

import jwt
from django.conf import settings
from django.utils import timezone
from ninja.security import HttpBearer

logger = logging.getLogger('accounts')


def _now_utc():
    return timezone.now()


def create_access_token(user_id: str) -> str:
    payload = {
        'sub': user_id,
        'type': 'access',
        'iat': _now_utc().timestamp(),
        'exp': (_now_utc() + timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp(),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm='HS256')


def create_refresh_token(user_id: str) -> str:
    payload = {
        'sub': user_id,
        'type': 'refresh',
        'iat': _now_utc().timestamp(),
        'exp': (_now_utc() + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)).timestamp(),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm='HS256')


def decode_token(token: str, expected_type: str = 'access') -> dict | None:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=['HS256'])
        if payload.get('type') != expected_type:
            return None
        return payload
    except jwt.ExpiredSignatureError:
        logger.debug("JWT expired")
        return None
    except jwt.InvalidTokenError as e:
        logger.debug("JWT invalid: %s", e)
        return None


def issue_token_pair(user_id: str) -> dict:
    return {
        'access_token': create_access_token(str(user_id)),
        'refresh_token': create_refresh_token(str(user_id)),
        'token_type': 'bearer',
    }


class JWTAuth(HttpBearer):
    """Ninja security class — resolves token to User or returns None (401)."""

    def authenticate(self, request, token: str):
        from accounts.models import User
        payload = decode_token(token, expected_type='access')
        if not payload:
            return None
        try:
            user = User.objects.get(id=payload['sub'], is_active=True)
            return user
        except User.DoesNotExist:
            return None


jwt_auth = JWTAuth()
