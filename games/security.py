"""HMAC verification for the internal callback endpoint from the Rust engine."""
import hashlib
import hmac

from django.conf import settings
from ninja.errors import HttpError

SIGNATURE_HEADER = 'X-Engine-Signature'


def verify_engine_signature(request):
    secret = getattr(settings, 'RUST_ENGINE_SECRET', '') or ''
    if not secret:
        raise HttpError(503, "Internal engine callback is not configured.")

    signature = request.headers.get(SIGNATURE_HEADER, '')
    if not signature:
        raise HttpError(401, "Missing signature header.")

    if signature.startswith('sha256='):
        signature = signature[len('sha256='):]

    expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HttpError(401, "Invalid signature.")
