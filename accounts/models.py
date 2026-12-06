import uuid
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    ADMIN = 'admin', 'Admin'
    HOST = 'host', 'Host'
    PLAYER = 'player', 'Player'


class UserManager(BaseUserManager):
    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('Username is required')
        user = self.model(username=username, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_guest(self, username):
        email = f"{username.lower()}@fakemail.com"
        return self.create_user(
            username=username,
            email=email,
            is_guest=True,
            role=Role.PLAYER,
        )

    def create_superuser(self, username, password, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', Role.ADMIN)
        return self.create_user(username, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    username = models.CharField(max_length=100, unique=True)
    display_name = models.CharField(max_length=100, blank=True)

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PLAYER)
    is_guest = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.username

    @property
    def is_host(self):
        return self.role == Role.HOST

    @property
    def has_verified_identity(self):
        return self.email_verified or self.phone_verified

    @property
    def get_full_name(self):
        return self.username or self.email or ""   # or however you store it
    @property
    def get_short_name(self):
        return self.username or self.email or "" # or first_name


class SocialAccount(models.Model):
    """Links a user to a Google/Facebook OAuth identity."""

    PROVIDER_GOOGLE = 'google'
    PROVIDER_FACEBOOK = 'facebook'
    PROVIDER_CHOICES = [
        (PROVIDER_GOOGLE, 'Google'),
        (PROVIDER_FACEBOOK, 'Facebook'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='social_accounts')
    provider = models.CharField(max_length=50, choices=PROVIDER_CHOICES)
    provider_id = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('provider', 'provider_id')

    def __str__(self):
        return f"{self.provider}:{self.provider_id}"


class VerificationToken(models.Model):
    """Single-purpose tokens for OTP (phone), email verification, and password reset."""

    PURPOSE_OTP_LOGIN = 'otp_login'
    PURPOSE_OTP_REGISTER = 'otp_register'
    PURPOSE_EMAIL_VERIFY = 'email_verify'
    PURPOSE_PASSWORD_RESET = 'password_reset'
    PURPOSE_CHOICES = [
        (PURPOSE_OTP_LOGIN, 'OTP Login'),
        (PURPOSE_OTP_REGISTER, 'OTP Register'),
        (PURPOSE_EMAIL_VERIFY, 'Email Verification'),
        (PURPOSE_PASSWORD_RESET, 'Password Reset'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # user is null during phone registration (user not yet created)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tokens', null=True, blank=True)
    purpose = models.CharField(max_length=30, choices=PURPOSE_CHOICES)
    token = models.CharField(max_length=255)
    # phone used for OTP flows (before user exists)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['token', 'purpose']),
            models.Index(fields=['phone', 'purpose']),
        ]

    def is_valid(self):
        return not self.is_used and self.expires_at > timezone.now()

    def __str__(self):
        return f"{self.purpose}:{self.token[:8]}…"
