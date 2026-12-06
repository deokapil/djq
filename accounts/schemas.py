from typing import Optional
from pydantic import EmailStr, field_validator
from ninja import Schema


# ── Auth ──────────────────────────────────────────────────────────────────────

class EmailRegisterIn(Schema):
    email: EmailStr
    password: str
    username: Optional[str] = None
    display_name: Optional[str] = None

    @field_validator('password')
    @classmethod
    def password_min_length(cls, v):
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters')
        return v


class EmailLoginIn(Schema):
    email: EmailStr
    password: str


class OTPSendIn(Schema):
    phone: str
    purpose: str = 'otp_login'  # 'otp_login' or 'otp_register'

    @field_validator('phone')
    @classmethod
    def phone_format(cls, v):
        cleaned = v.strip().replace(' ', '')
        if not cleaned.startswith('+') or len(cleaned) < 8:
            raise ValueError('Phone must be in international format e.g. +911234567890')
        return cleaned

    @field_validator('purpose')
    @classmethod
    def purpose_valid(cls, v):
        if v not in ('otp_login', 'otp_register'):
            raise ValueError("purpose must be 'otp_login' or 'otp_register'")
        return v


class OTPVerifyIn(Schema):
    phone: str
    otp: str
    # For register: optional fields to set on the new account
    display_name: Optional[str] = None


class OAuthLoginIn(Schema):
    provider: str   # 'google' or 'facebook'
    access_token: str

    @field_validator('provider')
    @classmethod
    def provider_valid(cls, v):
        if v not in ('google', 'facebook'):
            raise ValueError("provider must be 'google' or 'facebook'")
        return v


class TokenRefreshIn(Schema):
    refresh_token: str


class PasswordForgotIn(Schema):
    email: EmailStr


class PasswordResetIn(Schema):
    token: str
    new_password: str

    @field_validator('new_password')
    @classmethod
    def password_min_length(cls, v):
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters')
        return v


# ── Token responses ───────────────────────────────────────────────────────────

class TokenOut(Schema):
    access_token: str
    refresh_token: str
    token_type: str = 'bearer'


class OTPSentOut(Schema):
    detail: str
    # In dev mode, return OTP for easy testing
    otp: Optional[str] = None


# ── User ──────────────────────────────────────────────────────────────────────

class UserOut(Schema):
    id: str
    username: str
    email: Optional[str] = None
    phone: Optional[str] = None
    display_name: str
    role: str
    is_guest: bool
    email_verified: bool
    phone_verified: bool

    @staticmethod
    def from_orm_str_id(user):
        return UserOut(
            id=str(user.id),
            username=user.username,
            email=user.email,
            phone=user.phone,
            display_name=user.display_name,
            role=user.role,
            is_guest=user.is_guest,
            email_verified=user.email_verified,
            phone_verified=user.phone_verified,
        )


class ProfileUpdateIn(Schema):
    display_name: Optional[str] = None
    username: Optional[str] = None


class EmailVerifyRequestIn(Schema):
    email: EmailStr


class EmailVerifyConfirmIn(Schema):
    token: str


class MergeAccountIn(Schema):
    """Upgrade a guest account by supplying real credentials."""
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    password: Optional[str] = None


class MessageOut(Schema):
    detail: str
