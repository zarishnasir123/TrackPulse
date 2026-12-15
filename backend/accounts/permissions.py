from functools import wraps

from core.api import error_response


def authentication_required():
    response = error_response(
        "authentication_required", "A valid access token is required.", status=401
    )
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


def require_auth(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if (
            getattr(request, "auth_session", None) is None
            or not request.user.is_authenticated
            or not request.user.is_active
        ):
            return authentication_required()
        return view(request, *args, **kwargs)

    return wrapped


require_authenticated = require_auth


def require_roles(*roles):
    def decorate(view):
        @require_auth
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                return error_response(
                    "permission_denied", "You do not have access to this action.", status=403
                )
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def require_owner(user, owner_id):
    if not user.is_authenticated or not user.is_active:
        return authentication_required()
    if user.pk != owner_id:
        return error_response("resource_not_found", "Resource not found.", status=404)
    return None
