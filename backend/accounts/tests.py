from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import close_old_connections, connections
from django.http import JsonResponse
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import include, path
from django.utils import timezone

from .models import AuthRateBucket, AuthSession, RefreshToken
from .permissions import require_auth, require_authenticated, require_owner, require_roles
from .rate_limits import consume


User = get_user_model()
CSRF = "/api/auth/csrf/"
REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
ME = "/api/auth/me/"
REFRESH = "/api/auth/refresh/"
LOGOUT = "/api/auth/logout/"
LOGOUT_ALL = "/api/auth/logout-all/"
SESSIONS = "/api/auth/sessions/"
CHANGE_PASSWORD = "/api/auth/change-password/"
REFRESH_COOKIE = "trackpulse_refresh"
PASSWORD = "Calm-Lunar-Cascade-835!"
NEW_PASSWORD = "Gentle-Autumn-Pebble-576!"


@require_authenticated
def identity_view(request):
    return JsonResponse({"id": request.user.pk})


@require_auth
@require_roles(User.Role.RIDER, User.Role.DISPATCHER)
def role_view(request):
    return JsonResponse({"role": request.user.role})


urlpatterns = [
    path("", include("config.urls")),
    path("api/test/identity/", identity_view),
    path("api/test/role/", role_view),
]


def new_client():
    return Client(enforce_csrf_checks=True)


def csrf_token(client):
    return client.get(CSRF).json()["csrf_token"]


def post_json(client, url, data="", access_token=None, **headers):
    if access_token is not None:
        headers["HTTP_AUTHORIZATION"] = f"Bearer {access_token}"
    return client.post(
        url,
        data,
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf_token(client),
        **headers,
    )


def get_api(client, url, access_token):
    return client.get(url, HTTP_AUTHORIZATION=f"Bearer {access_token}")


def decode_token(access_token):
    return jwt.decode(
        access_token,
        settings.TRACKPULSE_JWT_SIGNING_KEY,
        algorithms=["HS256"],
        issuer=settings.TRACKPULSE_JWT_ISSUER,
        audience=settings.TRACKPULSE_JWT_AUDIENCE,
    )


class AuthAssertions:
    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status)
        error = response.json()["error"]
        self.assertEqual(error["code"], code)
        self.assertTrue(error["message"])
        return error


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class JWTAuthTests(AuthAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="fleet_customer", email="customer@example.test", password=PASSWORD,
        )
        cls.other = User.objects.create_user(
            username="fleet_rider", email="rider@example.test", password=PASSWORD, role=User.Role.RIDER,
        )
        cls.inactive = User.objects.create_user(
            username="inactive_customer", email="inactive@example.test", password=PASSWORD, is_active=False,
        )

    def setUp(self):
        self.client = new_client()

    def register(self, **overrides):
        fields = {
            "username": "new_customer",
            "email": "new@example.test",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        fields.update(overrides)
        return post_json(self.client, REGISTER, fields)

    def login(self, *, client=None, user=None, password=PASSWORD, email=None):
        client = self.client if client is None else client
        user = self.user if user is None else user
        return post_json(client, LOGIN, {"email": email or user.email, "password": password})

    def sign_in(self, **kwargs):
        result = self.login(**kwargs)
        self.assertEqual(result.status_code, 200)
        return result.json()["access_token"]

    def test_public_registration_creates_customer_with_hashed_password(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        user_info = response.json()["user"]
        customer = User.objects.get(pk=user_info["id"])
        self.assertEqual(
            user_info,
            {"id": customer.pk, "username": "new_customer", "email": "new@example.test", "role": User.Role.CUSTOMER},
        )
        self.assertTrue(customer.check_password(PASSWORD))
        self.assertFalse(customer.is_staff)
        self.assertFalse(customer.is_superuser)
        self.assertNotIn(REFRESH_COOKIE, response.cookies)
        self.assertFalse(AuthSession.objects.filter(user=customer).exists())

    def test_registration_rejects_duplicate_username_and_email_case_insensitively(self):
        for field, value in (
            ("username", self.user.username),
            ("email", self.user.email),
            ("email", self.user.email.upper()),
        ):
            with self.subTest(field=field, value=value):
                error = self.assert_error(self.register(**{field: value}), 400, "validation_error")
                self.assertIn(field, error["fields"])

    def test_public_registration_requires_email_and_rejects_privileges_and_weak_password(self):
        self.assert_error(self.register(email=""), 400, "validation_error")
        self.assert_error(
            self.register(role="ADMIN", is_staff=True, is_superuser=True), 400, "validation_error",
        )
        self.assert_error(self.register(password1="123", password2="123"), 400, "validation_error")
        self.assertFalse(User.objects.filter(username="new_customer").exists())

    def test_email_login_issues_short_access_and_httponly_refresh_cookie(self):
        response = self.login(email=self.user.email.upper())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), {"access_token", "token_type", "expires_in", "user"})
        self.assertEqual(data["token_type"], "Bearer")
        self.assertEqual(data["expires_in"], 900)
        self.assertTrue(response.cookies[REFRESH_COOKIE]["httponly"])
        self.assertEqual(jwt.get_unverified_header(data["access_token"])["alg"], "HS256")
        claims = decode_token(data["access_token"])
        self.assertTrue({"sub", "sid", "jti", "token_type", "iat", "exp", "iss", "aud"} <= claims.keys())
        self.assertEqual(claims["sub"], str(self.user.pk))
        self.assertEqual(claims["token_type"], "access")
        self.assertEqual(claims["exp"] - claims["iat"], 900)
        session = AuthSession.objects.get(pk=claims["sid"], user=self.user)
        self.assertAlmostEqual((session.expires_at - session.created_at).total_seconds(), 604800, delta=5)
        self.assertEqual(RefreshToken.objects.filter(session=session).count(), 1)
        me = get_api(self.client, ME, data["access_token"])
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"], data["user"])

    def test_invalid_credentials_and_inactive_accounts_share_error(self):
        responses = [
            self.login(password="Wrong-Password-289!"),
            self.login(email="not_found@example.test"),
            self.login(user=self.inactive),
        ]
        for response in responses:
            self.assert_error(response, 401, "invalid_credentials")
            self.assertNotIn(REFRESH_COOKIE, response.cookies)
            self.assertEqual(response.json(), responses[0].json())

    def test_me_requires_bearer_and_checks_expiry_and_signature(self):
        access = self.sign_in()
        self.assert_error(self.client.get(ME), 401, "authentication_required")
        claims = decode_token(access)
        now = int(timezone.now().timestamp())
        expired_claims = {**claims, "exp": now - 1, "iat": now - 901}
        expired = jwt.encode(expired_claims, settings.TRACKPULSE_JWT_SIGNING_KEY, algorithm="HS256")
        wrong_key = "different-isolated-test-key-" * 3
        invalid = jwt.encode(claims, wrong_key, algorithm="HS256")
        foreign_issuer = jwt.encode({**claims, "iss": "foreign"}, settings.TRACKPULSE_JWT_SIGNING_KEY, algorithm="HS256")
        foreign_audience = jwt.encode({**claims, "aud": "foreign"}, settings.TRACKPULSE_JWT_SIGNING_KEY, algorithm="HS256")
        for token in (expired, invalid, foreign_issuer, foreign_audience):
            self.assert_error(get_api(self.client, ME, token), 401, "authentication_required")

    def test_disabled_account_is_denied_on_next_bearer_request(self):
        access = self.sign_in()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")
        self.assert_error(post_json(self.client, REFRESH), 401, "invalid_refresh_token")

    def test_csrf_applies_to_every_unsafe_endpoint_and_untrusted_origin(self):
        access = self.sign_in()
        session_id = decode_token(access)["sid"]
        csrf_token(self.client)
        for url in (REGISTER, LOGIN, REFRESH, LOGOUT, LOGOUT_ALL, CHANGE_PASSWORD):
            response = self.client.post(
                url, "", content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {access}",
            )
            self.assert_error(response, 403, "csrf_failed")
        response = self.client.delete(f"{SESSIONS}{session_id}/", HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assert_error(response, 403, "csrf_failed")
        response = post_json(
            self.client, LOGIN, {"email": self.user.email, "password": PASSWORD},
            HTTP_ORIGIN="https://untrusted.example",
        )
        self.assert_error(response, 403, "csrf_failed")

    def test_refresh_rotates_cookie_and_preserves_family_deadline(self):
        access = self.sign_in()
        first_cookie = self.client.cookies[REFRESH_COOKIE].value
        session = AuthSession.objects.get(pk=decode_token(access)["sid"])
        deadline = session.expires_at
        first = RefreshToken.objects.get(session=session)

        refreshed = post_json(self.client, REFRESH)
        self.assertEqual(refreshed.status_code, 200)
        data = refreshed.json()
        self.assertEqual(set(data), {"access_token", "token_type", "expires_in"})
        self.assertNotEqual(self.client.cookies[REFRESH_COOKIE].value, first_cookie)
        self.assertTrue(refreshed.cookies[REFRESH_COOKIE]["httponly"])
        self.assertEqual(decode_token(data["access_token"])["sid"], str(session.pk))
        self.assertEqual(get_api(self.client, ME, data["access_token"]).status_code, 200)
        first.refresh_from_db()
        session.refresh_from_db()
        self.assertIsNotNone(first.consumed_at)
        self.assertEqual(session.expires_at, deadline)
        replacement = RefreshToken.objects.get(session=session, consumed_at__isnull=True)
        self.assertEqual(replacement.expires_at, deadline)

    def test_refresh_reuse_revokes_only_the_affected_family(self):
        access = self.sign_in()
        first_cookie = self.client.cookies[REFRESH_COOKIE].value
        other_device = new_client()
        other_access = self.sign_in(client=other_device)
        rotated = post_json(self.client, REFRESH).json()["access_token"]

        reused = new_client()
        reused.cookies[REFRESH_COOKIE] = first_cookie
        self.assert_error(post_json(reused, REFRESH), 401, "invalid_refresh_token")
        session = AuthSession.objects.get(pk=decode_token(access)["sid"])
        self.assertIsNotNone(session.revoked_at)
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")
        self.assert_error(get_api(self.client, ME, rotated), 401, "authentication_required")
        self.assert_error(post_json(self.client, REFRESH), 401, "invalid_refresh_token")
        self.assertEqual(get_api(other_device, ME, other_access).status_code, 200)

    def test_missing_or_expired_refresh_cookie_is_rejected(self):
        self.assert_error(post_json(self.client, REFRESH), 401, "invalid_refresh_token")
        access = self.sign_in()
        past = timezone.now() - timedelta(seconds=1)
        started = past - timedelta(days=7)
        session_id = decode_token(access)["sid"]
        AuthSession.objects.filter(pk=session_id).update(
            created_at=started, last_refreshed_at=started, expires_at=past,
        )
        RefreshToken.objects.filter(session_id=session_id).update(issued_at=started, expires_at=past)
        self.assert_error(post_json(self.client, REFRESH), 401, "invalid_refresh_token")
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")

    def test_logout_revokes_current_session_only_and_clears_cookie(self):
        access = self.sign_in()
        other_device = new_client()
        other = self.sign_in(client=other_device)
        response = post_json(self.client, LOGOUT, access_token=access)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(int(response.cookies[REFRESH_COOKIE]["max-age"]), 0)
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")
        self.assert_error(post_json(self.client, REFRESH), 401, "invalid_refresh_token")
        self.assertEqual(get_api(other_device, ME, other).status_code, 200)

    def test_logout_all_revokes_current_and_other_sessions(self):
        access = self.sign_in()
        other_device = new_client()
        other = self.sign_in(client=other_device)
        response = post_json(self.client, LOGOUT_ALL, access_token=access)
        self.assertEqual(response.status_code, 204)
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")
        self.assert_error(get_api(other_device, ME, other), 401, "authentication_required")
        self.assert_error(post_json(other_device, REFRESH), 401, "invalid_refresh_token")

    def test_session_listing_and_revocation_use_ownership(self):
        access = self.sign_in()
        current_id = decode_token(access)["sid"]
        other = self.sign_in(client=new_client())
        other_id = decode_token(other)["sid"]
        foreign = self.sign_in(client=new_client(), user=self.other)
        foreign_id = decode_token(foreign)["sid"]
        response = get_api(self.client, SESSIONS, access)
        self.assertEqual(response.status_code, 200)
        sessions = {session["id"]: session for session in response.json()["sessions"]}
        self.assertEqual(set(sessions), {current_id, other_id})
        self.assertEqual(
            set(sessions[current_id]),
            {"id", "device", "created_at", "last_refreshed_at", "expires_at", "is_current"},
        )
        self.assertTrue(sessions[current_id]["is_current"])
        self.assertFalse(sessions[other_id]["is_current"])

        csrf = csrf_token(self.client)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {access}", "HTTP_X_CSRFTOKEN": csrf}
        refused = self.client.delete(f"{SESSIONS}{foreign_id}/", **headers)
        self.assert_error(refused, 404, "session_not_found")
        self.assertIsNone(AuthSession.objects.get(pk=foreign_id).revoked_at)
        response = self.client.delete(f"{SESSIONS}{other_id}/", **headers)
        self.assertEqual(response.status_code, 204)
        self.assertNotIn(REFRESH_COOKIE, response.cookies)
        self.assert_error(get_api(self.client, ME, other), 401, "authentication_required")
        response = self.client.delete(f"{SESSIONS}{current_id}/", **headers)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(int(response.cookies[REFRESH_COOKIE]["max-age"]), 0)
        self.assert_error(get_api(self.client, ME, access), 401, "authentication_required")

    def test_password_change_validates_current_password_and_revokes_all_sessions(self):
        first = self.sign_in()
        other_client = new_client()
        other = self.sign_in(client=other_client)
        data = {"current_password": PASSWORD, "new_password": NEW_PASSWORD, "new_password_confirmation": NEW_PASSWORD}
        self.assert_error(
            post_json(self.client, CHANGE_PASSWORD, {**data, "current_password": "Wrong!"}, first),
            400,
            "validation_error",
        )
        self.assertEqual(get_api(self.client, ME, first).status_code, 200)
        response = post_json(self.client, CHANGE_PASSWORD, data, first)
        self.assertEqual(response.status_code, 204)
        self.assert_error(get_api(self.client, ME, first), 401, "authentication_required")
        self.assert_error(get_api(other_client, ME, other), 401, "authentication_required")
        self.assert_error(post_json(other_client, REFRESH), 401, "invalid_refresh_token")
        self.assert_error(self.login(), 401, "invalid_credentials")
        self.assertEqual(self.login(password=NEW_PASSWORD).status_code, 200)

    @override_settings(AUTH_RATE_LIMITS={"login": (2, 3600), "register": (2, 3600), "refresh": (2, 3600)})
    def test_login_and_refresh_rate_limits_share_workers_and_ignore_forwarded_ip(self):
        for _ in range(2):
            self.assert_error(self.login(password="Invalid!"), 401, "invalid_credentials")
        second_client = new_client()
        login = post_json(
            second_client, LOGIN, {"email": self.user.email, "password": PASSWORD},
            HTTP_X_FORWARDED_FOR="203.0.113.12",
        )
        self.assert_error(login, 429, "rate_limited")
        self.assertIn(int(login["Retry-After"]), range(1, 3601))
        for _ in range(2):
            self.assert_error(post_json(second_client, REFRESH), 401, "invalid_refresh_token")
        refresh = post_json(self.client, REFRESH)
        self.assert_error(refresh, 429, "rate_limited")
        self.assertEqual(self.register().status_code, 201)

    @override_settings(ROOT_URLCONF=__name__)
    def test_reusable_permissions_use_current_role_and_owner(self):
        self.assert_error(self.client.get("/api/test/identity/"), 401, "authentication_required")
        access = self.sign_in()
        self.assertEqual(get_api(self.client, "/api/test/identity/", access).status_code, 200)
        self.assert_error(get_api(self.client, "/api/test/role/", access), 403, "permission_denied")
        User.objects.filter(pk=self.user.pk).update(role=User.Role.RIDER)
        self.assertEqual(get_api(self.client, "/api/test/role/", access).json(), {"role": User.Role.RIDER})
        self.assertIsNone(require_owner(self.user, self.user.pk))
        self.assertIsNotNone(require_owner(self.user, self.other.pk))


    def test_csrf_bootstrap_and_json_request_guards(self):
        masked = csrf_token(self.client)
        cookie = self.client.cookies[settings.CSRF_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertNotEqual(masked, cookie.value)
        invalid_json = self.client.post(LOGIN, "{", content_type="application/json", HTTP_X_CSRFTOKEN=masked)
        self.assert_error(invalid_json, 400, "invalid_json")
        unsupported = self.client.post(LOGIN, "body", content_type="text/plain", HTTP_X_CSRFTOKEN=masked)
        self.assert_error(unsupported, 415, "unsupported_media_type")

    def test_password_reset_outside_api_invalidates_access_and_refresh(self):
        browser = new_client()
        login = post_json(browser, LOGIN, {"email": self.user.email, "password": PASSWORD})
        self.assertEqual(login.status_code, 200)
        access = login.json()["access_token"]

        self.user.set_password("Updated-by-admin-209!?")
        self.user.save(update_fields=("password",))

        self.assertEqual(get_api(browser, ME, access).status_code, 401)
        self.assertEqual(post_json(browser, REFRESH).status_code, 401)

    def test_django_admin_session_does_not_authenticate_jwt_api(self):
        self.client.force_login(self.user)
        self.assert_error(self.client.get(ME), 401, "authentication_required")

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RefreshConcurrencyTests(AuthAssertions, TransactionTestCase):
    def test_two_clients_with_same_cookie_rotate_once_and_revoke_the_family(self):
        user = User.objects.create_user(username="concurrent_user", email="race@example.test", password=PASSWORD)
        primary = new_client()
        sign_in = post_json(primary, LOGIN, {"email": user.email, "password": PASSWORD})
        self.assertEqual(sign_in.status_code, 200)
        cookie = primary.cookies[REFRESH_COOKIE].value
        barrier = Barrier(2)

        def refresh():
            close_old_connections()
            try:
                client = new_client()
                client.cookies[REFRESH_COOKIE] = cookie
                token = csrf_token(client)
                barrier.wait(timeout=10)
                return client.post(REFRESH, "", content_type="application/json", HTTP_X_CSRFTOKEN=token)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            attempts = [executor.submit(refresh) for _ in range(2)]
            results = sorted((attempt.result(timeout=20) for attempt in attempts), key=lambda response: response.status_code)
        succeeded, replay = results
        self.assertEqual(succeeded.status_code, 200)
        self.assert_error(replay, 401, "invalid_refresh_token")
        session = AuthSession.objects.get(user=user)
        self.assertIsNotNone(session.revoked_at)
        self.assertEqual(RefreshToken.objects.filter(session=session).count(), 2)
        self.assert_error(
            get_api(primary, ME, succeeded.json()["access_token"]),
            401,
            "authentication_required",
        )


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminProvisioningTests(TestCase):
    def test_non_superuser_cannot_open_user_provisioning(self):
        permissions = Permission.objects.filter(
            content_type__app_label="accounts", content_type__model="user",
        )
        for role in (User.Role.RIDER, User.Role.ADMIN):
            with self.subTest(role=role):
                staff = User.objects.create_user(
                    username=f"staff_{role.lower()}", email=f"{role.lower()}@example.test",
                    password=PASSWORD, role=role, is_staff=True,
                )
                staff.user_permissions.set(permissions)
                self.client.force_login(staff)
                response = self.client.get("/admin/accounts/user/add/")
                self.assertEqual(response.status_code, 403)
                self.client.logout()

    def test_superuser_can_open_user_provisioning(self):
        admin = User.objects.create_superuser(username="fleet_admin", email="admin@example.test", password=PASSWORD)
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/accounts/user/add/").status_code, 200)


class RateBucketTransactionTests(TransactionTestCase):
    def test_concurrent_first_requests_cannot_exceed_shared_limit(self):
        start = Barrier(4)

        def attempt():
            try:
                start.wait(timeout=5)
                return consume("concurrent-login", 2, 60)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as workers:
            attempts = list(workers.map(lambda _: attempt(), range(4)))

        self.assertEqual(attempts.count(None), 2)
        self.assertTrue(all(wait is None or 1 <= wait <= 60 for wait in attempts))
        self.assertEqual(AuthRateBucket.objects.get(pk="concurrent-login").count, 2)

    def test_expired_bucket_starts_new_window(self):
        AuthRateBucket.objects.create(
            key="expired-login",
            count=2,
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertIsNone(consume("expired-login", 2, 60))
        self.assertEqual(AuthRateBucket.objects.get(pk="expired-login").count, 1)
