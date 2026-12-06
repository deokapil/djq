import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class QuestionTag(models.Model):
    """A category/value pair for classifying questions, e.g. tag_type='subject', tag_name='history'."""

    tag_type = models.CharField(max_length=50)
    tag_name = models.CharField(max_length=100)

    class Meta:
        db_table = 'question_tags'
        ordering = ['tag_type', 'tag_name']
        constraints = [
            models.UniqueConstraint(fields=['tag_type', 'tag_name'], name='unique_tag_type_name'),
        ]

    def __str__(self):
        return f"{self.tag_type}:{self.tag_name}"


class Question(models.Model):
    """Standalone question model - can be reused across rounds"""

    QUESTION_TYPES = [
        ('multiple_choice', 'Multiple Choice'),
        ('fill_blanks', 'Fill in the Blanks'),
        ('true_false', 'True/False'),
        ('short_answer', 'Short Answer'),
        ('matching', 'Matching'),
        ('ordering', 'Ordering'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question_type = models.CharField(max_length=50, choices=QUESTION_TYPES)
    question_text = models.TextField()

    # JSONB fields for flexible data
    question_data = models.JSONField(
        default=dict,
        blank=True,
        help_text='Additional question configuration (time_limit, shuffle, etc.)'
    )
    answer_config = models.JSONField(
        default=dict,
        blank=True,
        help_text='Answer options, correct answers, and validation rules'
    )

    # JSONB for question-level evaluation configuration
    evaluation_config = models.JSONField(
        default=dict,
        blank=True,
        help_text='Question-level evaluation rules (negative_marking, partial_credit, etc.)'
    )

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='questions')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'questions'
        indexes = [
            models.Index(fields=['question_type']),
            models.Index(fields=['created_by']),
        ]

    def __str__(self):
        return f"{self.question_type}: {self.question_text[:50]}"

    def clean(self):
        """Validate question data based on type"""
        super().clean()

        if self.question_type == 'multiple_choice':
            self._validate_multiple_choice()
        elif self.question_type == 'fill_blanks':
            self._validate_fill_blanks()
        elif self.question_type == 'true_false':
            self._validate_true_false()

    def _validate_multiple_choice(self):
        """Validate multiple choice question structure"""
        if 'options' not in self.answer_config:
            raise ValidationError('Multiple choice questions must have options')

        options = self.answer_config.get('options', [])
        if not isinstance(options, list) or len(options) < 2:
            raise ValidationError('Multiple choice must have at least 2 options')

        has_correct = any(opt.get('correct', False) for opt in options)
        if not has_correct:
            raise ValidationError('At least one option must be marked as correct')

    def _validate_fill_blanks(self):
        """Validate fill in the blanks question structure"""
        if 'blanks' not in self.answer_config:
            raise ValidationError('Fill blanks questions must have blanks configuration')

        template = self.question_data.get('template', '')
        blanks = self.answer_config.get('blanks', [])

        if not template or not blanks:
            raise ValidationError('Fill blanks must have template and blank answers')

    def _validate_true_false(self):
        """Validate true/false question structure"""
        if 'correct_answer' not in self.answer_config:
            raise ValidationError('True/False questions must have correct_answer')

        correct = self.answer_config.get('correct_answer')
        if not isinstance(correct, bool):
            raise ValidationError('correct_answer must be boolean')


class QuestionMedia(models.Model):
    """Media attachments for questions"""

    MEDIA_TYPES = [
        ('image', 'Image'),
        ('video', 'Video'),
        ('audio', 'Audio'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='media')
    media_type = models.CharField(max_length=20, choices=MEDIA_TYPES)
    file = models.FileField(upload_to='question_media/%Y/%m/%d/')
    file_url = models.URLField(max_length=500, blank=True, null=True)
    file_size = models.IntegerField(blank=True, null=True)
    mime_type = models.CharField(max_length=100, blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'question_media'
        verbose_name_plural = 'Question Media'

    def __str__(self):
        return f"{self.media_type} for {self.question_id}"


def create_multiple_choice_question(question_text, options, **kwargs):
    """
    Helper to create multiple choice question

    options format: [
        {'id': 'a', 'text': 'Option A', 'correct': True},
        {'id': 'b', 'text': 'Option B', 'correct': False},
    ]
    """
    question_data = {
        'allow_multiple': kwargs.get('allow_multiple', False),
        'shuffle_options': kwargs.get('shuffle_options', True),
        'time_limit': kwargs.get('time_limit', None),
    }

    answer_config = {
        'options': options
    }

    return Question.objects.create(
        question_type='multiple_choice',
        question_text=question_text,
        question_data=question_data,
        answer_config=answer_config,
        created_by=kwargs.get('created_by', None),
    )


def create_fill_blanks_question(question_text, template, blanks, **kwargs):
    """
    Helper to create fill in the blanks question

    blanks format: [
        {'position': 1, 'accepted_answers': ['Paris', 'paris'], 'points': 5},
        {'position': 2, 'accepted_answers': ['France'], 'points': 5},
    ]
    """
    question_data = {
        'template': template,
        'case_sensitive': kwargs.get('case_sensitive', False),
        'partial_credit': kwargs.get('partial_credit', True),
    }

    answer_config = {
        'blanks': blanks
    }

    return Question.objects.create(
        question_type='fill_blanks',
        question_text=question_text,
        question_data=question_data,
        answer_config=answer_config,
        created_by = kwargs.get('created_by', None),
    )


def create_true_false_question(quiz, question_text, correct_answer, **kwargs):
    """Helper to create true/false question"""
    answer_config = {
        'correct_answer': correct_answer
    }

    return Question.objects.create(
        quiz=quiz,
        question_type='true_false',
        question_text=question_text,
        answer_config=answer_config,
        order_position=kwargs.get('order_position', 0)
    )