"""Presigned upload URL generation for question media (host/admin only)."""
import logging
import uuid

from django.conf import settings
from ninja import Router
from ninja.errors import HttpError

from accounts.auth import jwt_auth
from accounts.models import Role
from games.schemas import MediaUploadIn, MediaUploadOut

logger = logging.getLogger('games')
router = Router()


@router.post('/upload/', response=MediaUploadOut, auth=jwt_auth, summary="Presigned S3 URL for media upload")
def request_upload_url(request, payload: MediaUploadIn):
    user = request.auth
    if user.role not in (Role.HOST, Role.ADMIN):
        raise HttpError(403, "Only hosts can upload media.")

    if payload.media_type not in settings.MEDIA_UPLOAD_MAX_BYTES:
        raise HttpError(422, f"Unsupported media_type: {payload.media_type}")

    allowed_mimes = settings.MEDIA_ALLOWED_MIME.get(payload.media_type, set())
    if payload.content_type not in allowed_mimes:
        raise HttpError(422, f"Unsupported content_type '{payload.content_type}' for {payload.media_type}.")

    max_bytes = settings.MEDIA_UPLOAD_MAX_BYTES[payload.media_type]
    if payload.file_size > max_bytes:
        raise HttpError(422, f"File exceeds the {max_bytes} byte limit for {payload.media_type}.")

    bucket = getattr(settings, 'AWS_STORAGE_BUCKET_NAME', '')
    if not bucket:
        raise HttpError(503, "Media uploads are not configured.")

    try:
        import boto3
    except ImportError:
        raise HttpError(503, "Media uploads are not configured.")

    key = f"question_media/{uuid.uuid4()}/{payload.filename}"
    try:
        client = boto3.client(
            's3',
            region_name=getattr(settings, 'AWS_S3_REGION_NAME', None),
            aws_access_key_id=getattr(settings, 'AWS_ACCESS_KEY_ID', None) or None,
            aws_secret_access_key=getattr(settings, 'AWS_SECRET_ACCESS_KEY', None) or None,
        )
        presigned = client.generate_presigned_post(
            Bucket=bucket,
            Key=key,
            Fields={'Content-Type': payload.content_type},
            Conditions=[
                {'Content-Type': payload.content_type},
                ['content-length-range', 0, max_bytes],
            ],
            ExpiresIn=900,
        )
    except Exception as e:
        logger.error("Presigned URL generation failed: %s", e)
        raise HttpError(503, "Could not generate an upload URL.")

    return MediaUploadOut(
        upload_url=presigned['url'],
        fields=presigned['fields'],
        expires_in=900,
    )
