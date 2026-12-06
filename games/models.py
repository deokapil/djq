import secrets
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from games.fields import EncryptedCharField

# Unambiguous alphabet for join codes: no 0/O, 1/I/L.
JOIN_CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
JOIN_CODE_LENGTH = 8

MIN_TIME_PER_QUESTION_MS = 5000
MAX_TIME_PER_QUESTION_MS = 120000


class GameStatus(models.TextChoices):
    DRAFT = 'draft', 'Draft'
    SCHEDULED = 'scheduled', 'Scheduled'
    LIVE = 'live', 'Live'
    ENDED = 'ended', 'Ended'


def _generate_join_code() -> str:
    return ''.join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


class Game(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='games'
    )
    status = models.CharField(max_length=20, choices=GameStatus.choices, default=GameStatus.DRAFT)

    scheduled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    max_players = models.PositiveIntegerField(default=500)
    join_code = models.CharField(max_length=JOIN_CODE_LENGTH, unique=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'games'
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.join_code:
            self.join_code = self._generate_unique_join_code()
        super().save(*args, **kwargs)

    @staticmethod
    def _generate_unique_join_code() -> str:
        for _ in range(20):
            code = _generate_join_code()
            if not Game.objects.filter(join_code=code).exists():
                return code
        raise RuntimeError("Could not generate a unique join code.")

    # ── Redis contract — keys/channels are derived, never stored ────────────
    @property
    def definition_key(self) -> str:
        return f"game:{self.id}:definition"

    @property
    def control_channel(self) -> str:
        return f"game:{self.id}:control"

    @property
    def redis_channel(self) -> str:
        """The Rust-engine-owned state channel. Django must never write to this."""
        return f"game:{self.id}:state"

    def can_join(self, *, late_join_window_seconds: int, now=None) -> bool:
        now = now or timezone.now()
        if self.status == GameStatus.SCHEDULED:
            return True
        if self.status == GameStatus.LIVE and self.started_at:
            return (now - self.started_at).total_seconds() <= late_join_window_seconds
        return False


class Round(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='rounds')
    order = models.PositiveIntegerField()
    profile_type = models.CharField(max_length=50)
    name = models.CharField(max_length=255)
    question_count = models.PositiveIntegerField()
    time_per_question_ms = models.PositiveIntegerField(
        validators=[
            MinValueValidator(MIN_TIME_PER_QUESTION_MS),
            MaxValueValidator(MAX_TIME_PER_QUESTION_MS),
        ]
    )
    mid_leaderboard = models.BooleanField(default=False)
    scoring_config = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'game_rounds'
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['game', 'order'], name='unique_round_order_per_game'),
            models.CheckConstraint(
                condition=models.Q(time_per_question_ms__gte=MIN_TIME_PER_QUESTION_MS)
                & models.Q(time_per_question_ms__lte=MAX_TIME_PER_QUESTION_MS),
                name='round_time_per_question_ms_range',
            ),
        ]

    def __str__(self):
        return f"{self.game.title} - Round {self.order}: {self.name}"


class RoundQuestion(models.Model):
    """Links a reusable `questions.Question` into a round, at a given order.

    Questions live in their own app so the same question can be linked into
    many rounds/games — this is the join table, not the question content.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    round = models.ForeignKey(Round, on_delete=models.CASCADE, related_name='round_questions')
    question = models.ForeignKey(
        'questions.Question', on_delete=models.CASCADE, related_name='round_links'
    )
    order = models.PositiveIntegerField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'game_round_questions'
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['round', 'order'], name='unique_round_question_order'),
            models.UniqueConstraint(fields=['round', 'question'], name='unique_question_per_round'),
        ]

    def __str__(self):
        return f"{self.round} - #{self.order}"


class Prize(models.Model):
    CLAIM_URL = 'url'
    CLAIM_CODE = 'code'
    CLAIM_MANUAL = 'manual'
    CLAIM_TYPE_CHOICES = [
        (CLAIM_URL, 'URL'),
        (CLAIM_CODE, 'Code'),
        (CLAIM_MANUAL, 'Manual'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='prizes')
    rank = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=100)
    value_display = models.CharField(max_length=200)
    claim_url = models.URLField(blank=True, null=True)
    claim_type = models.CharField(max_length=20, choices=CLAIM_TYPE_CHOICES)
    claim_code = EncryptedCharField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'game_prizes'
        ordering = ['rank']
        constraints = [
            models.UniqueConstraint(fields=['game', 'rank'], name='unique_prize_rank_per_game'),
        ]

    def __str__(self):
        return f"{self.game.title} - Rank {self.rank}: {self.label}"

    def clean(self):
        super().clean()
        if self.claim_type == self.CLAIM_URL and not self.claim_url:
            raise ValidationError("claim_url is required when claim_type is 'url'.")
        if self.claim_type == self.CLAIM_CODE and not self.claim_code:
            raise ValidationError("claim_code is required when claim_type is 'code'.")


class GameSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    game = models.OneToOneField(Game, on_delete=models.CASCADE, related_name='session')
    player_count = models.PositiveIntegerField(default=0)
    peak_player_count = models.PositiveIntegerField(default=0)
    final_leaderboard = models.JSONField(default=list, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'game_sessions'

    def __str__(self):
        return f"Session for {self.game.title}"


class GamePlayer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='players')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='joined_games'
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'game_players'
        constraints = [
            models.UniqueConstraint(fields=['game', 'user'], name='unique_player_per_game'),
        ]
        ordering = ['joined_at']

    def __str__(self):
        return f"{self.user.username} in {self.game.title}"
