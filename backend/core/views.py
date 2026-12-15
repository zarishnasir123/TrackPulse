from django.http import JsonResponse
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