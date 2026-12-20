from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from .models import AuthSession
from .tokens import MAX_TOKEN_LENGTH, decode_token


def find_active_session(session_id, user_id):
    """Return the session with its user, or None if it is over.

    It is over once it expires or is revoked, the account is deactivated, or the password changes.
    """
    session = AuthSession.objects.select_related("user").filter(
        pk=session_id,
        user_id=user_id,
        user__is_active=True,
        expires_at__gt=timezone.now(),
        revoked_at__isnull=True,
    ).first()
    if session is None or not constant_time_compare(
        session.password_state, session.user.get_session_auth_hash()
    ):
        return None
    return session


class JWTAuthenticationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info.startswith("/api/"):
            request.auth_session = self.get_session(request)
            request.user = (
                request.auth_session.user if request.auth_session is not None else AnonymousUser()
            )
            request.auser = lambda: self.get_async_user(request)

        return self.get_response(request)

    @staticmethod
    async def get_async_user(request):
        return request.user

    @staticmethod
    def get_session(request):
        header = request.headers.get("Authorization", "")
        if not header or len(header) > MAX_TOKEN_LENGTH + len("Bearer "):
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None

        claims = decode_token(parts[1], "access")
        if claims is None:
            return None
        return find_active_session(claims.session_id, claims.user_id)
