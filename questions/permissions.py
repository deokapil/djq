"""Ownership checks: hosts manage questions they authored, admins manage all."""
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from accounts.models import Role
from questions.models import Question


def get_owned_question(request, question_id) -> Question:
    question = get_object_or_404(
        Question.objects.select_related('created_by').prefetch_related('tags'),
        id=question_id,
    )
    user = request.auth
    if question.created_by_id != user.id and user.role != Role.ADMIN:
        raise HttpError(403, "You do not have permission to manage this question.")
    return question
