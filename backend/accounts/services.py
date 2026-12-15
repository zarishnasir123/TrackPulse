from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .models import AuditLog, AuthSession, RefreshToken, User
from .tokens import decode_token, issue_token_pair


class DuplicateAccount(Exception):
    def __init__(self, field):
        self.field = field


class InvalidSession(Exception):
    pass


class PasswordChangeRejected(Exception):
    def __init__(self, fields):
        self.fields = fields


def _audit(user, action, *, session=None):
    AuditLog.objects.create(
        actor=user,
        action=action,
        resource_type="auth_session" if session is not None else "user",
        resource_id=str(session.pk if session is not None else user.pk),
    )


def register_customer(form):
    user = form.save(commit=False)
    user.role = User.Role.CUSTOMER
    try:
        with transaction.atomic():
            user.save()
            _audit(user, "CUSTOMER_REGISTERED")
    except IntegrityError:
        if User.objects.for_login_email(user.email).exists():
            raise DuplicateAccount("email") from None
        if User.objects.filter(username=user.username).exists():
            raise DuplicateAccount("username") from None
        raise
    return user


def _new_pair(session, now):
    refresh_token = RefreshToken.objects.create(
        session=session, issued_at=now, expires_at=session.expires_at
    )
    return issue_token_pair(session, refresh_token, now)


@sensitive_variables("password")
@transaction.atomic
def start_session(email, password, device):
    user = User.objects.for_login_email(email).select_for_update().first()
    if user is None:
        # Match Django's dummy hashing for a nonexistent login identifier.
        User().set_password(password)
        return None
    if not user.check_password(password) or not user.is_active:
        return None

    now = timezone.now().replace(microsecond=0)
    session = AuthSession.objects.create(
        user=user,
        device=device,
        password_state=user.get_session_auth_hash(),
        created_at=now,
        expires_at=now + settings.TRACKPULSE_REFRESH_TOKEN_LIFETIME,
    )
    _audit(user, "LOGIN", session=session)
    return user, _new_pair(session, now)


def _active_sessions(user, now):
    return AuthSession.objects.filter(
        user=user, expires_at__gt=now, revoked_at__isnull=True
    )


def active_sessions(user):
    return _active_sessions(user, timezone.now()).filter(
        password_state=user.get_session_auth_hash()
    ).order_by("-created_at", "id")


def _lock_active_session(user, session_id, now):
    if user is None:
        return None
    return _active_sessions(user, now).select_for_update().filter(
        pk=session_id, password_state=user.get_session_auth_hash()
    ).first()


def _revoke_sessions(sessions, now):
    session_ids = list(sessions.values_list("pk", flat=True))
    AuthSession.objects.filter(pk__in=session_ids).update(revoked_at=now)
    RefreshToken.objects.filter(
        session_id__in=session_ids, revoked_at__isnull=True
    ).update(revoked_at=now)


@sensitive_variables("raw_token")
@transaction.atomic
def rotate_refresh_token(raw_token):
    claims = decode_token(raw_token, "refresh")
    if claims is None:
        return None

    # Every session write acquires the user lock before locking its session.
    user = User.objects.select_for_update().filter(pk=claims.user_id, is_active=True).first()
    now = timezone.now()
    session = _lock_active_session(user, claims.session_id, now)
    if session is None:
        return None

    token = RefreshToken.objects.select_for_update().filter(
        session=session, pk=claims.token_id, expires_at__gt=now
    ).first()
    if token is None:
        return None
    if token.consumed_at is not None or token.revoked_at is not None:
        _revoke_sessions(AuthSession.objects.filter(pk=session.pk), now)
        _audit(user, "REFRESH_REUSE_DETECTED", session=session)
        # Returning commits the family revocation before the view sends a 401.
        return None

    token.consumed_at = now
    token.save(update_fields=("consumed_at",))
    session.last_refreshed_at = now
    session.save(update_fields=("last_refreshed_at",))
    _audit(user, "REFRESH_ROTATED", session=session)
    return _new_pair(session, now)


def _lock_authorized_user(user_id, session_id):
    user = User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
    now = timezone.now()
    session = _lock_active_session(user, session_id, now)
    if session is None:
        raise InvalidSession
    return user, session, now


@transaction.atomic
def end_session(user_id, current_session_id, target_session_id):
    user, current, now = _lock_authorized_user(user_id, current_session_id)
    if target_session_id == current.pk:
        target = current
    else:
        target = _lock_active_session(user, target_session_id, now)
    if target is None:
        return False
    _revoke_sessions(AuthSession.objects.filter(pk=target.pk), now)
    _audit(user, "SESSION_REVOKED", session=target)
    return True


@transaction.atomic
def end_all_sessions(user_id, current_session_id):
    user, _, now = _lock_authorized_user(user_id, current_session_id)
    _revoke_sessions(_active_sessions(user, now), now)
    _audit(user, "ALL_SESSIONS_REVOKED")


@sensitive_variables("current_password", "new_password")
@transaction.atomic
def change_password(user_id, current_session_id, current_password, new_password):
    user, _, now = _lock_authorized_user(user_id, current_session_id)
    if not user.check_password(current_password):
        raise PasswordChangeRejected({"current_password": ["Current password is incorrect."]})
    try:
        validate_password(new_password, user=user)
    except ValidationError as exc:
        raise PasswordChangeRejected({"new_password": exc.messages}) from None
    user.set_password(new_password)
    user.save(update_fields=("password",))
    _revoke_sessions(_active_sessions(user, now), now)
    _audit(user, "PASSWORD_CHANGED")
