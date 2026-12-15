from functools import wraps

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token, rotate_token
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from core.api import error_response, read_json

from .forms import ChangePasswordForm, CustomerRegistrationForm, LoginForm, validate_json_form
from .permissions import authentication_required, require_auth
from .rate_limits import limit_auth_attempts
from .services import (
    DuplicateAccount,
    InvalidSession,
    PasswordChangeRejected,
    active_sessions,
    change_password,
    end_all_sessions,
    end_session,
    register_customer,
    rotate_refresh_token,
    start_session,
)


def _auth_endpoint(method):
    def decorate(view):
        @never_cache
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method != method:
                response = error_response(
                    "method_not_allowed", "HTTP method not allowed.", status=405
                )
                response.headers["Allow"] = method
                return response
            try:
                return view(request, *args, **kwargs)
            except InvalidSession:
                return authentication_required()

        return wrapped

    return decorate


def _user_data(user):
    return {"id": user.pk, "username": user.username, "email": user.email, "role": user.role}


def _set_refresh_cookie(response, value="", *, max_age=0):
    response.set_cookie(
        settings.TRACKPULSE_REFRESH_COOKIE_NAME,
        value,
        max_age=max_age,
        path=settings.TRACKPULSE_REFRESH_COOKIE_PATH,
        secure=settings.TRACKPULSE_REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="Lax",
    )
    return response


def _token_response(pair, *, user=None):
    data = {"access_token": pair.access_token, "token_type": "Bearer", "expires_in": pair.expires_in}
    if user is not None:
        data["user"] = _user_data(user)
    remaining = (pair.refresh_expires_at - timezone.now()).total_seconds()
    return _set_refresh_cookie(JsonResponse(data), pair.refresh_token, max_age=max(1, int(remaining)))


def _validation_error(fields):
    return error_response(
        "validation_error", "Check the submitted fields.", status=400, fields=fields
    )


@sensitive_variables("data", "form")
def _read_form(request, form_class):
    data, error = read_json(request)
    if error is not None:
        return None, error
    form, fields = validate_json_form(form_class, data)
    if fields is not None:
        return None, _validation_error(fields)
    return form, None


@_auth_endpoint("GET")
def csrf(request):
    return JsonResponse({"csrf_token": get_token(request)})


@_auth_endpoint("POST")
@limit_auth_attempts("register")
def register(request):
    form, error = _read_form(request, CustomerRegistrationForm)
    if error is not None:
        return error
    try:
        user = register_customer(form)
    except DuplicateAccount as exc:
        return _validation_error({exc.field: [f"A user with that {exc.field} already exists."]})
    return JsonResponse({"user": _user_data(user)}, status=201)


@_auth_endpoint("POST")
@limit_auth_attempts("login")
def sign_in(request):
    form, error = _read_form(request, LoginForm)
    if error is not None:
        return error

    user_agent = request.headers.get("User-Agent", "")[:200]
    device = "".join(char for char in user_agent if char.isprintable()).strip()
    result = start_session(**form.cleaned_data, device=device)
    if result is None:
        return error_response(
            "invalid_credentials", "Invalid email or password.", status=401
        )
    user, pair = result
    rotate_token(request)
    return _token_response(pair, user=user)


@_auth_endpoint("POST")
@limit_auth_attempts("refresh")
@sensitive_variables("raw_token")
def refresh(request):
    raw_token = request.COOKIES.get(settings.TRACKPULSE_REFRESH_COOKIE_NAME)
    pair = rotate_refresh_token(raw_token)
    if pair is None:
        return _set_refresh_cookie(error_response(
            "invalid_refresh_token", "The refresh token is invalid or expired.", status=401
        ))
    return _token_response(pair)


@_auth_endpoint("GET")
@require_auth
def current_user(request):
    return JsonResponse({"user": _user_data(request.user)})


@_auth_endpoint("POST")
@require_auth
def sign_out(request):
    session_id = request.auth_session.pk
    end_session(request.user.pk, session_id, session_id)
    return _set_refresh_cookie(HttpResponse(status=204))


@_auth_endpoint("POST")
@require_auth
def sign_out_all(request):
    end_all_sessions(request.user.pk, request.auth_session.pk)
    return _set_refresh_cookie(HttpResponse(status=204))


@_auth_endpoint("POST")
@require_auth
def update_password(request):
    form, error = _read_form(request, ChangePasswordForm)
    if error is not None:
        return error
    try:
        change_password(
            request.user.pk,
            request.auth_session.pk,
            form.cleaned_data["current_password"],
            form.cleaned_data["new_password"],
        )
    except PasswordChangeRejected as exc:
        return _validation_error(exc.fields)
    return _set_refresh_cookie(HttpResponse(status=204))


@_auth_endpoint("GET")
@require_auth
def sessions(request):
    current_id = request.auth_session.pk
    return JsonResponse({"sessions": [
        {
            "id": str(session.pk),
            "device": session.device,
            "created_at": session.created_at,
            "last_refreshed_at": session.last_refreshed_at,
            "expires_at": session.expires_at,
            "is_current": session.pk == current_id,
        }
        for session in active_sessions(request.user)
    ]})


@_auth_endpoint("DELETE")
@require_auth
def revoke_session(request, session_id):
    current_id = request.auth_session.pk
    if not end_session(request.user.pk, current_id, session_id):
        return error_response("session_not_found", "Session not found.", status=404)
    response = HttpResponse(status=204)
    if current_id == session_id:
        return _set_refresh_cookie(response)
    return response
