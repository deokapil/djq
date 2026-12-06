import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.utils import timezone

from games.models import Game, Round


class AdCampaign(models.Model):
    class OwnerType(models.TextChoices):
        PLATFORM = "platform", "Platform"
        CREATOR = "creator", "Quiz Creator"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_APPROVAL = "pending_approval", "Pending Approval"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_type = models.CharField(max_length=20, choices=OwnerType.choices, default=OwnerType.PLATFORM)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ad_campaigns",
    )

    name = models.CharField(max_length=200)
    advertiser_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)

    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)

    budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    impression_limit = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ad_campaigns"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(owner_type="platform", owner__isnull=True)
                | models.Q(owner_type="creator", owner__isnull=False),
                name="campaign_owner_type_matches_owner",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.owner_type})"

    def clean(self):
        super().clean()
        if self.owner_type == self.OwnerType.PLATFORM and self.owner is not None:
            raise ValidationError("Platform campaigns must not have an owner.")
        if self.owner_type == self.OwnerType.CREATOR and self.owner is None:
            raise ValidationError("Creator campaigns must have an owner.")
        if self.starts_at and self.ends_at and self.starts_at >= self.ends_at:
            raise ValidationError("starts_at must be earlier than ends_at.")

    def is_active_and_approved(self, now=None):
        now = now or timezone.now()
        if self.status != self.Status.ACTIVE:
            return False
        if self.starts_at and now < self.starts_at:
            return False
        if self.ends_at and now >= self.ends_at:
            return False
        return True

    def can_be_managed_by(self, user):
        from accounts.models import Role
        if user.role == Role.ADMIN:
            return True
        return self.owner_id == user.id


class AdCreative(models.Model):
    class MediaType(models.TextChoices):
        IMAGE = "image", "Image"
        VIDEO = "video", "Video"
        TEXT = "text", "Text"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(AdCampaign, on_delete=models.CASCADE, related_name="creatives")

    headline = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)

    media_type = models.CharField(max_length=20, choices=MediaType.choices)
    media_url = models.URLField(blank=True, null=True)
    click_url = models.URLField(blank=True, null=True)

    duration_seconds = models.PositiveIntegerField(default=10)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ad_creatives"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.headline or self.id} ({self.media_type})"

    def clean(self):
        super().clean()
        if self.media_type in (self.MediaType.IMAGE, self.MediaType.VIDEO) and not self.media_url:
            raise ValidationError("Image and video creatives require a media URL.")
        if self.media_url:
            URLValidator()(self.media_url)
        if self.click_url:
            URLValidator()(self.click_url)
        if self.duration_seconds < 1:
            raise ValidationError("duration_seconds must be at least 1.")


class GameAdBreak(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="ad_breaks")
    after_round = models.ForeignKey(Round, on_delete=models.CASCADE, related_name="ad_breaks")
    campaign = models.ForeignKey(AdCampaign, on_delete=models.PROTECT)

    enabled = models.BooleanField(default=True)
    max_ads = models.PositiveIntegerField(default=1)
    max_duration_seconds = models.PositiveIntegerField(default=30)
    skip_after_seconds = models.PositiveIntegerField(default=5)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "game_ad_breaks"
        ordering = ["after_round__order", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["game", "after_round"], name="unique_ad_break_per_round_per_game"),
            models.CheckConstraint(
                condition=models.Q(max_ads__gte=1),
                name="ad_break_max_ads_at_least_one",
            ),
        ]

    def __str__(self):
        return f"Ad break after round {self.after_round_id} in game {self.game_id}"

    def clean(self):
        super().clean()
        if self.after_round_id and self.game_id and self.after_round.game_id != self.game_id:
            raise ValidationError("after_round must belong to the same game.")
        if self.campaign_id and not self.campaign.is_active_and_approved():
            raise ValidationError("Campaign must be active and within its scheduling window.")
        if self.skip_after_seconds and self.max_duration_seconds and self.skip_after_seconds > self.max_duration_seconds:
            raise ValidationError("skip_after_seconds cannot exceed max_duration_seconds.")


class AdImpression(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creative = models.ForeignKey(AdCreative, on_delete=models.CASCADE, related_name="impressions")
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="ad_impressions")
    player = models.ForeignKey(
        "games.GamePlayer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ad_impressions",
    )

    shown_at = models.DateTimeField(auto_now_add=True)
    viewed_duration_seconds = models.PositiveIntegerField(default=0)
    completed = models.BooleanField(default=False)
    clicked = models.BooleanField(default=False)
    clicked_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ad_impressions"
        ordering = ["-shown_at"]

    def __str__(self):
        return f"Impression {self.id} for creative {self.creative_id}"
