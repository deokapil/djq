"""Question bank CRUD + tagging. Questions are reusable across games/rounds."""
from typing import List, Optional
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import Router
from ninja.errors import HttpError

from accounts.auth import jwt_auth
from accounts.models import Role
from questions.models import Question, QuestionTag
from questions.permissions import get_owned_question
from questions.schemas import (
    MessageOut,
    QuestionCreateIn,
    QuestionOut,
    QuestionTagIn,
    QuestionTagOut,
    QuestionUpdateIn,
)

router = Router()


def _require_host_or_admin(request):
    if request.auth.role not in (Role.HOST, Role.ADMIN):
        raise HttpError(403, "Only hosts or admins can manage questions.")


# ── Tags ─────────────────────────────────────────────────────────────────────

@router.get('/tags/', response=List[QuestionTagOut], auth=jwt_auth, tags=["Question Tags"])
def list_tags(request, tag_type: Optional[str] = None):
    qs = QuestionTag.objects.all()
    if tag_type:
        qs = qs.filter(tag_type=tag_type)
    return qs


@router.post('/tags/', response=QuestionTagOut, auth=jwt_auth, tags=["Question Tags"])
def create_tag(request, payload: QuestionTagIn):
    _require_host_or_admin(request)
    tag, _ = QuestionTag.objects.get_or_create(tag_type=payload.tag_type, tag_name=payload.tag_name)
    return tag


@router.delete('/tags/{tag_id}/', response=MessageOut, auth=jwt_auth, tags=["Question Tags"])
def delete_tag(request, tag_id: int):
    if request.auth.role != Role.ADMIN:
        raise HttpError(403, "Only admins can delete tags.")
    tag = get_object_or_404(QuestionTag, id=tag_id)
    tag.delete()
    return {"detail": "Tag deleted."}


# ── Questions ────────────────────────────────────────────────────────────────

@router.get('/', response=List[QuestionOut], auth=jwt_auth, tags=["Questions"])
def list_questions(request, tag_id: Optional[int] = None):
    qs = Question.objects.prefetch_related('tags')
    if request.auth.role != Role.ADMIN:
        qs = qs.filter(created_by=request.auth)
    if tag_id:
        qs = qs.filter(tags__id=tag_id)
    return qs.distinct()


@router.post('/', response=QuestionOut, auth=jwt_auth, tags=["Questions"])
def create_question(request, payload: QuestionCreateIn):
    _require_host_or_admin(request)
    data = payload.dict(exclude={'tag_ids'})
    question = Question(created_by=request.auth, **data)
    try:
        with transaction.atomic():
            question.full_clean()
            question.save()
            if payload.tag_ids:
                question.tags.set(QuestionTag.objects.filter(id__in=payload.tag_ids))
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    return question


@router.get('/{question_id}/', response=QuestionOut, auth=jwt_auth, tags=["Questions"])
def get_question(request, question_id: UUID):
    return get_owned_question(request, question_id)


@router.patch('/{question_id}/', response=QuestionOut, auth=jwt_auth, tags=["Questions"])
def update_question(request, question_id: UUID, payload: QuestionUpdateIn):
    question = get_owned_question(request, question_id)
    changes = payload.dict(exclude_unset=True, exclude={'tag_ids'})
    for attr, value in changes.items():
        setattr(question, attr, value)
    try:
        with transaction.atomic():
            question.full_clean()
            question.save()
            if payload.tag_ids is not None:
                question.tags.set(QuestionTag.objects.filter(id__in=payload.tag_ids))
    except DjangoValidationError as e:
        raise HttpError(422, str(e))
    return question


@router.delete('/{question_id}/', response=MessageOut, auth=jwt_auth, tags=["Questions"])
def delete_question(request, question_id: UUID):
    question = get_owned_question(request, question_id)
    question.delete()
    return {"detail": "Question deleted."}
