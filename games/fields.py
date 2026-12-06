"""Field-level encryption for at-rest secrets (e.g. Prize.claim_code)."""
import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models

logger = logging.getLogger('games')


def _get_fernet_key() -> bytes:
    key = getattr(settings, 'FIELD_ENCRYPTION_KEY', '') or ''
    if key:
        return key.encode() if isinstance(key, str) else key
    # Dev fallback: deterministic key derived from SECRET_KEY, no extra config required.
    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def _get_fernet() -> Fernet:
    return Fernet(_get_fernet_key())


class EncryptedCharField(models.CharField):
    """Transparently Fernet-encrypts a CharField at rest.

    Note: encryption is non-deterministic, so this field cannot be used in
    `.filter(...)` lookups or unique constraints.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('max_length', 500)
        super().__init__(*args, **kwargs)

    def get_prep_value(self, value):
        if value is None or value == '':
            return value
        token = _get_fernet().encrypt(str(value).encode())
        return token.decode()

    def from_db_value(self, value, expression, connection):
        if value is None or value == '':
            return value
        try:
            return _get_fernet().decrypt(value.encode()).decode()
        except InvalidToken:
            logger.warning("EncryptedCharField: value not decryptable, returning raw.")
            return value
