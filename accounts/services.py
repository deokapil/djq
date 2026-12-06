"""Business logic for account management."""
import logging
import random
import secrets
import string

import requests
from django.conf import settings
from django.contrib.auth import authenticate
from django.core.mail import send_mail
from django.utils import timezone
from datetime import timedelta

from accounts.models import Role, SocialAccount, User, VerificationToken
from accounts.word_lists import ADJECTIVES, MODIFIERS, NOUNS

logger = logging.getLogger('accounts')


# ── Guest username generation ─────────────────────────────────────────────────

def _generate_guest_username() -> str:
    """Generate a fun username like 'FreakyHotSauce'."""
    for _ in range(20):
        name = random.choice(ADJECTIVES) + random.choice(MODIFIERS) + random.choice(NOUNS)
        if not User.objects.filter(username=name).exists():
            return name
    # Fallback: add a suffix
    base = random.choice(ADJECTIVES) + random.choice(NOUNS)
    suffix = ''.join(random.choices(string.digits, k=4))
    return f"{base}{suffix}"


# ── OTP helpers ───────────────────────────────────────────────────────────────

def _generate_otp(length: int = 6) -> str:
    return ''.join(random.choices(string.digits, k=length))


def _send_sms(phone: str, message: str) -> bool:
    if not settings.TWILIO_ACCOUNT_SID:
        logger.warning("Twilio not configured — OTP not sent to %s", phone)
        return False
    try:
        from twilio.rest import Client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.messages.create(body=message, from_=settings.TWILIO_PHONE_NUMBER, to=phone)
        return True
    except Exception as e:
        logger.error("Twilio send failed: %s", e)
        return False


def create_and_send_otp(phone: str, purpose: str) -> VerificationToken:
    """Create (or replace) an OTP for the given phone+purpose and attempt SMS send."""
    # Invalidate any existing unused OTP for same phone+purpose
    VerificationToken.objects.filter(
        phone=phone, purpose=purpose, is_used=False
    ).update(is_used=True)

    otp = _generate_otp()
    expires_at = timezone.now() + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    vt = VerificationToken.objects.create(
        purpose=purpose,
        token=otp,
        phone=phone,
        expires_at=expires_at,
    )
    _send_sms(phone, f"Your DJQuiz code is {otp}. Valid for {settings.OTP_EXPIRY_MINUTES} mins.")
    return vt


def verify_otp(phone: str, otp: str, purpose: str) -> VerificationToken | None:
    try:
        vt = VerificationToken.objects.get(phone=phone, token=otp, purpose=purpose, is_used=False)
    except VerificationToken.DoesNotExist:
        return None
    if not vt.is_valid():
        return None
    vt.is_used = True
    vt.save(update_fields=['is_used'])
    return vt


# ── Registration / Login ──────────────────────────────────────────────────────

def register_email(email: str, password: str, username: str | None = None, display_name: str = '') -> User:
    if User.objects.filter(email=email).exists():
        raise ValueError("An account with this email already exists.")
    if username and User.objects.filter(username=username).exists():
        raise ValueError("This username is already taken.")

    uname = username or email.split('@')[0]
    # Ensure uniqueness
    base = uname
    counter = 1
    while User.objects.filter(username=uname).exists():
        uname = f"{base}{counter}"
        counter += 1

    user = User.objects.create_user(
        username=uname,
        email=email,
        password=password,
        display_name=display_name or uname,
        role=Role.PLAYER,
    )
    _send_email_verification(user)
    return user


def login_email(email: str, password: str) -> User | None:
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return None
    if not user.check_password(password):
        return None
    return user


def login_or_register_phone(phone: str, display_name: str = '') -> User:
    """Called after OTP verified. Find or create user for this phone."""
    try:
        user = User.objects.get(phone=phone)
        if user.is_guest:
            # Upgrade guest: assign real phone
            user.is_guest = False
            user.phone_verified = True
            user.save(update_fields=['is_guest', 'phone_verified'])
        return user
    except User.DoesNotExist:
        uname = _generate_guest_username()
        user = User.objects.create_user(
            username=uname,
            phone=phone,
            display_name=display_name or uname,
            phone_verified=True,
        )
        return user


# ── Guest ─────────────────────────────────────────────────────────────────────

def create_guest() -> User:
    username = _generate_guest_username()
    return User.objects.create_guest(username=username)


# ── Social OAuth ──────────────────────────────────────────────────────────────

def _verify_google_token(access_token: str) -> dict | None:
    """Verify Google access token and return userinfo dict."""
    try:
        resp = requests.get(
            'https://www.googleapis.com/oauth2/v3/userinfo',
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=10,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        # Verify this token is for our app
        if settings.GOOGLE_CLIENT_ID and data.get('aud') != settings.GOOGLE_CLIENT_ID:
            logger.warning("Google token audience mismatch")
        return data
    except Exception as e:
        logger.error("Google token verify failed: %s", e)
        return None


def _verify_facebook_token(access_token: str) -> dict | None:
    """Verify Facebook access token and return user data."""
    try:
        # Verify token validity
        app_token = f"{settings.FACEBOOK_APP_ID}|{settings.FACEBOOK_APP_SECRET}"
        debug_resp = requests.get(
            'https://graph.facebook.com/debug_token',
            params={'input_token': access_token, 'access_token': app_token},
            timeout=10,
        )
        debug_data = debug_resp.json().get('data', {})
        if not debug_data.get('is_valid'):
            return None

        # Fetch user info
        user_resp = requests.get(
            'https://graph.facebook.com/me',
            params={'fields': 'id,email,name', 'access_token': access_token},
            timeout=10,
        )
        if user_resp.status_code != 200:
            return None
        data = user_resp.json()
        data['sub'] = data['id']  # normalise key
        return data
    except Exception as e:
        logger.error("Facebook token verify failed: %s", e)
        return None


def login_oauth(provider: str, access_token: str) -> User:
    """Validate social token, find or create user, handle account merging."""
    if provider == 'google':
        info = _verify_google_token(access_token)
    elif provider == 'facebook':
        info = _verify_facebook_token(access_token)
    else:
        raise ValueError(f"Unsupported provider: {provider}")

    if not info:
        raise PermissionError("Invalid or expired social token.")

    provider_id = str(info['sub'])
    email = info.get('email', '')
    name = info.get('name', info.get('given_name', ''))

    # 1. Check if social account already linked
    try:
        sa = SocialAccount.objects.select_related('user').get(provider=provider, provider_id=provider_id)
        return sa.user
    except SocialAccount.DoesNotExist:
        pass

    # 2. Merge with existing user by email
    user = None
    if email:
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            pass

    # 3. Create new user if not found
    if not user:
        uname = _generate_guest_username()
        user = User.objects.create_user(
            username=uname,
            email=email or None,
            display_name=name or uname,
            email_verified=bool(email),
        )

    SocialAccount.objects.create(
        user=user,
        provider=provider,
        provider_id=provider_id,
        email=email,
    )
    return user


# ── Email verification ────────────────────────────────────────────────────────

def _send_email_verification(user: User):
    token = secrets.token_urlsafe(32)
    VerificationToken.objects.create(
        user=user,
        purpose=VerificationToken.PURPOSE_EMAIL_VERIFY,
        token=token,
        email=user.email,
        expires_at=timezone.now() + timedelta(hours=24),
    )
    verify_url = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    try:
        send_mail(
            subject="Verify your DJQuiz email",
            message=f"Click to verify: {verify_url}",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=True,
        )
    except Exception as e:
        logger.error("Email send failed: %s", e)
    return token  # returned for dev/test visibility


def request_email_verification(user: User) -> str:
    """Re-send (or send) an email verification link."""
    # Invalidate previous
    VerificationToken.objects.filter(
        user=user, purpose=VerificationToken.PURPOSE_EMAIL_VERIFY, is_used=False
    ).update(is_used=True)
    return _send_email_verification(user)


def confirm_email(token: str) -> User:
    try:
        vt = VerificationToken.objects.select_related('user').get(
            token=token, purpose=VerificationToken.PURPOSE_EMAIL_VERIFY, is_used=False
        )
    except VerificationToken.DoesNotExist:
        raise ValueError("Invalid or expired token.")
    if not vt.is_valid():
        raise ValueError("Token has expired.")
    vt.is_used = True
    vt.save(update_fields=['is_used'])
    vt.user.email_verified = True
    vt.user.save(update_fields=['email_verified'])
    return vt.user


# ── Password reset ────────────────────────────────────────────────────────────

def request_password_reset(email: str) -> str | None:
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return None  # Silently ignore — don't leak existence

    VerificationToken.objects.filter(
        user=user, purpose=VerificationToken.PURPOSE_PASSWORD_RESET, is_used=False
    ).update(is_used=True)

    token = secrets.token_urlsafe(32)
    VerificationToken.objects.create(
        user=user,
        purpose=VerificationToken.PURPOSE_PASSWORD_RESET,
        token=token,
        email=email,
        expires_at=timezone.now() + timedelta(hours=2),
    )
    reset_url = f"{settings.FRONTEND_URL}/reset-password?token={token}"
    try:
        send_mail(
            subject="Reset your DJQuiz password",
            message=f"Click to reset: {reset_url}\n\nExpires in 2 hours.",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=True,
        )
    except Exception as e:
        logger.error("Password reset email failed: %s", e)
    return token  # returned for dev visibility


def confirm_password_reset(token: str, new_password: str) -> User:
    try:
        vt = VerificationToken.objects.select_related('user').get(
            token=token, purpose=VerificationToken.PURPOSE_PASSWORD_RESET, is_used=False
        )
    except VerificationToken.DoesNotExist:
        raise ValueError("Invalid or expired token.")
    if not vt.is_valid():
        raise ValueError("Token has expired.")
    vt.is_used = True
    vt.save(update_fields=['is_used'])
    user = vt.user
    user.set_password(new_password)
    user.save(update_fields=['password'])
    return user


# ── Account merging (guest upgrade) ──────────────────────────────────────────

def merge_guest_account(guest: User, email: str | None, phone: str | None, password: str | None) -> User:
    """Attach real credentials to a guest account. Merges if matching account exists."""
    if not guest.is_guest:
        raise ValueError("Account is not a guest — no merge needed.")

    if email:
        try:
            existing = User.objects.get(email=email)
            # Merge: transfer social accounts to existing, deactivate guest
            guest.social_accounts.update(user=existing)
            guest.is_active = False
            guest.save(update_fields=['is_active'])
            if password:
                existing.set_password(password)
                existing.save(update_fields=['password'])
            return existing
        except User.DoesNotExist:
            guest.email = email
            guest.is_guest = False
            if password:
                guest.set_password(password)
            guest.save()

    if phone:
        try:
            existing = User.objects.get(phone=phone)
            guest.social_accounts.update(user=existing)
            guest.is_active = False
            guest.save(update_fields=['is_active'])
            return existing
        except User.DoesNotExist:
            guest.phone = phone
            guest.is_guest = False
            guest.save()

    return guest
