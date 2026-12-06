"""
Test suite for accounts app.

Run with:
    python manage.py test accounts
    python manage.py test accounts --verbosity=2
"""
from unittest.mock import patch, MagicMock

from django.test import TestCase
from django.utils import timezone
from datetime import timedelta

from accounts import services
from accounts.auth import create_access_token, create_refresh_token, decode_token, issue_token_pair
from accounts.models import Role, SocialAccount, User, VerificationToken
from accounts.word_lists import ADJECTIVES, MODIFIERS, NOUNS

# ── Model tests ───────────────────────────────────────────────────────────────

class UserModelTest(TestCase):
    def test_create_user_basic(self):
        user = User.objects.create_user(username='testuser', email='test@example.com', password='pass1234')
        self.assertEqual(user.username, 'testuser')
        self.assertEqual(user.role, Role.PLAYER)
        self.assertFalse(user.is_guest)
        self.assertTrue(user.check_password('pass1234'))

    def test_create_guest(self):
        guest = User.objects.create_guest(username='FreakyHotSauce')
        self.assertTrue(guest.is_guest)
        self.assertEqual(guest.email, 'freakyhotsauce@fakemail.com')
        self.assertFalse(guest.has_password())

    def test_create_superuser(self):
        su = User.objects.create_superuser(username='admin', password='Admin1234!')
        self.assertTrue(su.is_staff)
        self.assertTrue(su.is_superuser)
        self.assertEqual(su.role, Role.ADMIN)

    def test_is_host_property(self):
        user = User.objects.create_user(username='host1', role=Role.HOST)
        self.assertTrue(user.is_host)
        user2 = User.objects.create_user(username='player1')
        self.assertFalse(user2.is_host)

    def test_has_verified_identity(self):
        user = User.objects.create_user(username='u1')
        self.assertFalse(user.has_verified_identity)
        user.email_verified = True
        self.assertTrue(user.has_verified_identity)

    def test_str(self):
        user = User.objects.create_user(username='cooluser')
        self.assertEqual(str(user), 'cooluser')


class VerificationTokenModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tok_user')

    def test_is_valid_true(self):
        vt = VerificationToken.objects.create(
            user=self.user,
            purpose=VerificationToken.PURPOSE_EMAIL_VERIFY,
            token='abc123',
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertTrue(vt.is_valid())

    def test_is_valid_expired(self):
        vt = VerificationToken.objects.create(
            user=self.user,
            purpose=VerificationToken.PURPOSE_EMAIL_VERIFY,
            token='abc123',
            expires_at=timezone.now() - timedelta(hours=1),
        )
        self.assertFalse(vt.is_valid())

    def test_is_valid_used(self):
        vt = VerificationToken.objects.create(
            user=self.user,
            purpose=VerificationToken.PURPOSE_EMAIL_VERIFY,
            token='abc123',
            is_used=True,
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertFalse(vt.is_valid())


# ── JWT auth tests ────────────────────────────────────────────────────────────

class JWTAuthTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='jwtuser', email='jwt@test.com')

    def test_issue_and_decode_access_token(self):
        token = create_access_token(str(self.user.id))
        payload = decode_token(token, 'access')
        self.assertIsNotNone(payload)
        self.assertEqual(payload['sub'], str(self.user.id))

    def test_issue_and_decode_refresh_token(self):
        token = create_refresh_token(str(self.user.id))
        payload = decode_token(token, 'refresh')
        self.assertIsNotNone(payload)

    def test_wrong_type_rejected(self):
        token = create_access_token(str(self.user.id))
        self.assertIsNone(decode_token(token, 'refresh'))

    def test_tampered_token_rejected(self):
        token = create_access_token(str(self.user.id)) + 'tampered'
        self.assertIsNone(decode_token(token))

    def test_issue_token_pair(self):
        pair = issue_token_pair(self.user.id)
        self.assertIn('access_token', pair)
        self.assertIn('refresh_token', pair)
        self.assertEqual(pair['token_type'], 'bearer')


# ── Service tests ─────────────────────────────────────────────────────────────

class GuestUsernameTest(TestCase):
    def test_generates_valid_username(self):
        guest = services.create_guest()
        self.assertTrue(guest.is_guest)
        self.assertGreater(len(guest.username), 0)
        self.assertTrue(guest.username[0].isupper())

    def test_unique_usernames(self):
        guests = [services.create_guest() for _ in range(10)]
        usernames = [g.username for g in guests]
        self.assertEqual(len(usernames), len(set(usernames)))

    def test_word_list_coverage(self):
        # Ensure at least 1000 possible combos
        combos = len(ADJECTIVES) * len(MODIFIERS) * len(NOUNS)
        self.assertGreaterEqual(combos, 1000)


class EmailRegistrationTest(TestCase):
    def test_register_creates_user(self):
        user = services.register_email('new@example.com', 'Password1!')
        self.assertEqual(user.email, 'new@example.com')
        self.assertFalse(user.email_verified)

    def test_duplicate_email_raises(self):
        services.register_email('dup@example.com', 'Password1!')
        with self.assertRaises(ValueError):
            services.register_email('dup@example.com', 'Other1234!')

    def test_custom_username(self):
        user = services.register_email('user@example.com', 'Pass1234!', username='coolname')
        self.assertEqual(user.username, 'coolname')

    def test_username_collision_gets_suffix(self):
        services.register_email('a@example.com', 'Pass1234!', username='clashname')
        user2 = services.register_email('b@example.com', 'Pass1234!', username='clashname')
        self.assertNotEqual(user2.username, 'clashname')
        self.assertTrue(user2.username.startswith('clashname'))


class EmailLoginTest(TestCase):
    def setUp(self):
        services.register_email('login@example.com', 'CorrectPass1!')

    def test_valid_login(self):
        user = services.login_email('login@example.com', 'CorrectPass1!')
        self.assertIsNotNone(user)

    def test_wrong_password(self):
        user = services.login_email('login@example.com', 'WrongPass!')
        self.assertIsNone(user)

    def test_nonexistent_email(self):
        user = services.login_email('nobody@example.com', 'Pass!')
        self.assertIsNone(user)


class OTPTest(TestCase):
    def test_create_otp(self):
        vt = services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        self.assertEqual(len(vt.token), 6)
        self.assertTrue(vt.token.isdigit())

    def test_verify_otp_success(self):
        vt = services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        result = services.verify_otp('+911234567890', vt.token, VerificationToken.PURPOSE_OTP_LOGIN)
        self.assertIsNotNone(result)
        self.assertTrue(result.is_used)

    def test_verify_otp_wrong_code(self):
        services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        result = services.verify_otp('+911234567890', '000000', VerificationToken.PURPOSE_OTP_LOGIN)
        self.assertIsNone(result)

    def test_verify_otp_replay_rejected(self):
        vt = services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        services.verify_otp('+911234567890', vt.token, VerificationToken.PURPOSE_OTP_LOGIN)
        # Second use should fail
        result = services.verify_otp('+911234567890', vt.token, VerificationToken.PURPOSE_OTP_LOGIN)
        self.assertIsNone(result)

    def test_otp_replaced_on_resend(self):
        vt1 = services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        vt2 = services.create_and_send_otp('+911234567890', VerificationToken.PURPOSE_OTP_LOGIN)
        vt1.refresh_from_db()
        self.assertTrue(vt1.is_used)  # Old OTP invalidated

    def test_phone_login_creates_user(self):
        services.create_and_send_otp('+910000000001', VerificationToken.PURPOSE_OTP_LOGIN)
        user = services.login_or_register_phone('+910000000001')
        self.assertIsNotNone(user)
        self.assertTrue(user.phone_verified)


class EmailVerificationTest(TestCase):
    def test_confirm_email_marks_verified(self):
        user = services.register_email('verify@example.com', 'Pass1234!')
        vt = VerificationToken.objects.filter(
            user=user, purpose=VerificationToken.PURPOSE_EMAIL_VERIFY, is_used=False
        ).first()
        self.assertIsNotNone(vt)
        services.confirm_email(vt.token)
        user.refresh_from_db()
        self.assertTrue(user.email_verified)

    def test_confirm_invalid_token_raises(self):
        with self.assertRaises(ValueError):
            services.confirm_email('badtoken')


class PasswordResetTest(TestCase):
    def setUp(self):
        self.user = services.register_email('reset@example.com', 'OldPass1!')

    def test_reset_flow(self):
        token = services.request_password_reset('reset@example.com')
        self.assertIsNotNone(token)
        services.confirm_password_reset(token, 'NewPass1!')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewPass1!'))

    def test_unknown_email_returns_none(self):
        result = services.request_password_reset('nobody@example.com')
        self.assertIsNone(result)

    def test_expired_token_raises(self):
        token = services.request_password_reset('reset@example.com')
        vt = VerificationToken.objects.get(token=token)
        vt.expires_at = timezone.now() - timedelta(hours=1)
        vt.save()
        with self.assertRaises(ValueError):
            services.confirm_password_reset(token, 'NewPass1!')


class GuestMergeTest(TestCase):
    def test_merge_guest_with_email(self):
        guest = services.create_guest()
        merged = services.merge_guest_account(guest, email='real@example.com', phone=None, password='RealPass1!')
        merged.refresh_from_db()
        self.assertFalse(merged.is_guest)
        self.assertEqual(merged.email, 'real@example.com')
        self.assertTrue(merged.check_password('RealPass1!'))

    def test_merge_guest_with_existing_email(self):
        real_user = services.register_email('existing@example.com', 'Pass1234!')
        guest = services.create_guest()
        merged = services.merge_guest_account(guest, email='existing@example.com', phone=None, password=None)
        self.assertEqual(merged.id, real_user.id)
        guest.refresh_from_db()
        self.assertFalse(guest.is_active)

    def test_merge_non_guest_raises(self):
        user = services.register_email('normal@example.com', 'Pass1234!')
        with self.assertRaises(ValueError):
            services.merge_guest_account(user, email='other@example.com', phone=None, password=None)


# ── API endpoint tests ────────────────────────────────────────────────────────

class APITestBase(TestCase):
    def setUp(self):
        from django.test import Client
        self.client = Client()
        self.base = '/api/v1/auth'

    def auth_headers(self, user):
        tokens = issue_token_pair(user.id)
        return {'HTTP_AUTHORIZATION': f'Bearer {tokens["access_token"]}'}


class RegisterAPITest(APITestBase):
    def test_register_success(self):
        resp = self.client.post(
            f'{self.base}/register',
            {'email': 'reg@test.com', 'password': 'Passw0rd!'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('access_token', data)

    def test_register_duplicate_email(self):
        services.register_email('dup2@test.com', 'Pass1234!')
        resp = self.client.post(
            f'{self.base}/register',
            {'email': 'dup2@test.com', 'password': 'Pass1234!'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_register_short_password(self):
        resp = self.client.post(
            f'{self.base}/register',
            {'email': 'short@test.com', 'password': '123'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 422)


class LoginAPITest(APITestBase):
    def setUp(self):
        super().setUp()
        services.register_email('login2@test.com', 'LoginPass1!')

    def test_login_success(self):
        resp = self.client.post(
            f'{self.base}/login',
            {'email': 'login2@test.com', 'password': 'LoginPass1!'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('access_token', resp.json())

    def test_login_wrong_password(self):
        resp = self.client.post(
            f'{self.base}/login',
            {'email': 'login2@test.com', 'password': 'WrongPass!'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 401)


class GuestAPITest(APITestBase):
    def test_create_guest(self):
        resp = self.client.post(f'{self.base}/guest', content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('access_token', resp.json())

    def test_guest_can_access_me(self):
        resp = self.client.post(f'{self.base}/guest', content_type='application/json')
        token = resp.json()['access_token']
        me_resp = self.client.get(
            f'{self.base}/me',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(me_resp.status_code, 200)
        self.assertTrue(me_resp.json()['is_guest'])


class OTPAPITest(APITestBase):
    def test_otp_send_and_verify(self):
        # Send OTP
        resp = self.client.post(
            f'{self.base}/otp/send',
            {'phone': '+919999999999', 'purpose': 'otp_login'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        otp = resp.json().get('otp')  # Only visible in DEBUG mode
        self.assertIsNotNone(otp)

        # Verify OTP
        resp2 = self.client.post(
            f'{self.base}/otp/verify',
            {'phone': '+919999999999', 'otp': otp},
            content_type='application/json',
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertIn('access_token', resp2.json())

    def test_otp_wrong_code(self):
        self.client.post(
            f'{self.base}/otp/send',
            {'phone': '+918888888888', 'purpose': 'otp_login'},
            content_type='application/json',
        )
        resp = self.client.post(
            f'{self.base}/otp/verify',
            {'phone': '+918888888888', 'otp': '000000'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 400)


class TokenRefreshAPITest(APITestBase):
    def test_refresh_returns_new_tokens(self):
        user = services.register_email('ref@test.com', 'Pass1234!')
        pair = issue_token_pair(user.id)
        resp = self.client.post(
            f'{self.base}/token/refresh',
            {'refresh_token': pair['refresh_token']},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('access_token', resp.json())

    def test_refresh_with_access_token_rejected(self):
        user = services.register_email('ref2@test.com', 'Pass1234!')
        pair = issue_token_pair(user.id)
        resp = self.client.post(
            f'{self.base}/token/refresh',
            {'refresh_token': pair['access_token']},  # wrong token type
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 401)


class MeAPITest(APITestBase):
    def test_me_requires_auth(self):
        resp = self.client.get(f'{self.base}/me')
        self.assertEqual(resp.status_code, 401)

    def test_update_profile(self):
        user = services.register_email('prof@test.com', 'Pass1234!')
        headers = self.auth_headers(user)
        resp = self.client.patch(
            f'{self.base}/me',
            {'display_name': 'New Name'},
            content_type='application/json',
            **headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['display_name'], 'New Name')
