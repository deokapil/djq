"""Django Ninja router for all account/auth endpoints."""
import logging
from typing import Optional

from django.conf import settings
from ninja import Router
from ninja.errors import HttpError

from accounts import services
from accounts.auth import decode_token, issue_token_pair, jwt_auth
from accounts.models import VerificationToken
from accounts.schemas import (
    EmailLoginIn,
    EmailRegisterIn,
    EmailVerifyConfirmIn,
    EmailVerifyRequestIn,
    MergeAccountIn,
    MessageOut,
    OAuthLoginIn,
    OTPSendIn,
    OTPSentOut,
    OTPVerifyIn,
    PasswordForgotIn,
    PasswordResetIn,
    ProfileUpdateIn,
    TokenOut,
    TokenRefreshIn,
    UserOut,
)

logger = logging.getLogger('accounts')
router = Router()


# ── Email registration & login ────────────────────────────────────────────────

@router.post('/register', response=TokenOut, summary="Register with email + password")
def register(request, payload: EmailRegisterIn):
    try:
        user = services.register_email(
            email=str(payload.email),
            password=payload.password,
            username=payload.username,
            display_name=payload.display_name or '',
        )
    except ValueError as e:
        raise HttpError(400, str(e))
    return issue_token_pair(user.id)


@router.post('/login', response=TokenOut, summary="Login with email + password")
def login(request, payload: EmailLoginIn):
    user = services.login_email(str(payload.email), payload.password)
    if not user:
        raise HttpError(401, "Invalid email or password.")
    if not user.is_active:
        raise HttpError(403, "Account deactivated.")
    return issue_token_pair(user.id)


# ── Phone / OTP ───────────────────────────────────────────────────────────────

@router.post('/otp/send', response=OTPSentOut, summary="Send OTP to phone")
def otp_send(request, payload: OTPSendIn):
    vt = services.create_and_send_otp(payload.phone, payload.purpose)
    response = OTPSentOut(detail=f"OTP sent to {payload.phone}.")
    if settings.DEBUG:
        response.otp = vt.token  # Expose in dev for testing
    return response


@router.post('/otp/verify', response=TokenOut, summary="Verify OTP — register or login")
def otp_verify(request, payload: OTPVerifyIn):
    purpose_map = {
        'otp_login': VerificationToken.PURPOSE_OTP_LOGIN,
        'otp_register': VerificationToken.PURPOSE_OTP_REGISTER,
    }
    # Try both purposes since client might not always specify
    vt = (
        services.verify_otp(payload.phone, payload.otp, VerificationToken.PURPOSE_OTP_LOGIN)
        or services.verify_otp(payload.phone, payload.otp, VerificationToken.PURPOSE_OTP_REGISTER)
    )
    if not vt:
        raise HttpError(400, "Invalid or expired OTP.")
    user = services.login_or_register_phone(payload.phone, payload.display_name or '')
    return issue_token_pair(user.id)


# ── Social OAuth ──────────────────────────────────────────────────────────────

@router.post('/oauth', response=TokenOut, summary="Login via Google or Facebook access token")
def oauth_login(request, payload: OAuthLoginIn):
    try:
        user = services.login_oauth(payload.provider, payload.access_token)
    except PermissionError as e:
        raise HttpError(401, str(e))
    except ValueError as e:
        raise HttpError(400, str(e))
    return issue_token_pair(user.id)


# ── Guest ─────────────────────────────────────────────────────────────────────

@router.post('/guest', response=TokenOut, summary="Create ephemeral guest account")
def create_guest(request):
    user = services.create_guest()
    logger.info("Guest created: %s", user.username)
    return issue_token_pair(user.id)


# ── Token refresh ─────────────────────────────────────────────────────────────

@router.post('/token/refresh', response=TokenOut, summary="Refresh access token")
def token_refresh(request, payload: TokenRefreshIn):
    from accounts.models import User
    pl = decode_token(payload.refresh_token, expected_type='refresh')
    if not pl:
        raise HttpError(401, "Invalid or expired refresh token.")
    try:
        user = User.objects.get(id=pl['sub'], is_active=True)
    except User.DoesNotExist:
        raise HttpError(401, "User not found.")
    return issue_token_pair(user.id)


# ── Password reset ────────────────────────────────────────────────────────────

@router.post('/password/forgot', response=MessageOut, summary="Request password reset email")
def password_forgot(request, payload: PasswordForgotIn):
    token = services.request_password_reset(str(payload.email))
    msg = MessageOut(detail="If that email exists, a reset link was sent.")
    # Dev convenience
    if settings.DEBUG and token:
        msg.detail += f" [DEV token: {token}]"
    return msg


@router.post('/password/reset', response=MessageOut, summary="Confirm password reset with token")
def password_reset(request, payload: PasswordResetIn):
    try:
        services.confirm_password_reset(payload.token, payload.new_password)
    except ValueError as e:
        raise HttpError(400, str(e))
    return MessageOut(detail="Password updated successfully.")


# ── Me (authenticated) ────────────────────────────────────────────────────────

@router.get('/me', response=UserOut, auth=jwt_auth, summary="Get current user profile")
def me(request):
    return UserOut.from_orm_str_id(request.auth)


@router.patch('/me', response=UserOut, auth=jwt_auth, summary="Update profile")
def update_me(request, payload: ProfileUpdateIn):
    from accounts.models import User
    user = request.auth
    if payload.username:
        if User.objects.filter(username=payload.username).exclude(id=user.id).exists():
            raise HttpError(400, "Username already taken.")
        user.username = payload.username
    if payload.display_name is not None:
        user.display_name = payload.display_name
    user.save()
    return UserOut.from_orm_str_id(user)


# ── Email verification ────────────────────────────────────────────────────────

@router.post('/verify-email/request', response=MessageOut, auth=jwt_auth, summary="Request email verification")
def verify_email_request(request, payload: EmailVerifyRequestIn):
    user = request.auth
    from accounts.models import User
    if user.email != str(payload.email):
        # Allow updating email before verification
        if User.objects.filter(email=str(payload.email)).exclude(id=user.id).exists():
            raise HttpError(400, "Email already registered to another account.")
        user.email = str(payload.email)
        user.email_verified = False
        user.save(update_fields=['email', 'email_verified'])
    token = services.request_email_verification(user)
    msg = MessageOut(detail="Verification email sent.")
    if settings.DEBUG:
        msg.detail += f" [DEV token: {token}]"
    return msg


@router.post('/verify-email/confirm', response=MessageOut, summary="Confirm email with token")
def verify_email_confirm(request, payload: EmailVerifyConfirmIn):
    try:
        services.confirm_email(payload.token)
    except ValueError as e:
        raise HttpError(400, str(e))
    return MessageOut(detail="Email verified successfully.")


# ── Account merge (guest upgrade) ─────────────────────────────────────────────

@router.post('/merge', response=TokenOut, auth=jwt_auth, summary="Upgrade guest by merging with real credentials")
def merge_account(request, payload: MergeAccountIn):
    user = request.auth
    if not payload.email and not payload.phone:
        raise HttpError(400, "Provide at least an email or phone to merge.")
    try:
        merged = services.merge_guest_account(
            guest=user,
            email=str(payload.email) if payload.email else None,
            phone=payload.phone,
            password=payload.password,
        )
    except ValueError as e:
        raise HttpError(400, str(e))
    return issue_token_pair(merged.id)
