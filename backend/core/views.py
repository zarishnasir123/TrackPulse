from pathlib import Path

from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.views import csrf as django_csrf
from django.views.decorators.cache import never_cache

from .api import error_response
from django.db import connection, DatabaseError
from django.views.decorators.http import require_GET


@require_GET
def health_check(request):

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")

    except DatabaseError:
        return JsonResponse(
            {
                "status": "unhealthy",
                "database": "unavailable"
            },
            status=503
        )

    return JsonResponse(
        {
            "service": "TrackPulse",
            "status": "healthy",
            "database": "connected"
        },
        status=200
    )


@never_cache
def csrf_failure(request, reason=""):
    if request.path_info.startswith("/api/"):
        return error_response("csrf_failed", "CSRF validation failed.", status=403)
    return django_csrf.csrf_failure(request, reason=reason)


@require_GET
def openapi_schema(request):
    spec = Path(__file__).with_name("openapi.json")
    return FileResponse(spec.open("rb"), content_type="application/json")


@require_GET
def api_docs(request):
    return render(request, "core/api_docs.html")
