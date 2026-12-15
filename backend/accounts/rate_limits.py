from datetime import timedelta
from functools import wraps
from ipaddress import ip_address
from math import ceil
from secrets import randbelow

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.api import error_response

from .models import AuthRateBucket


@transaction.atomic
def consume(bucket_key, limit, window_seconds):
    bucket, _ = AuthRateBucket.objects.select_for_update().get_or_create(
        key=bucket_key, defaults={"expires_at": timezone.now()}
    )
    now = timezone.now()
    if bucket.expires_at <= now:
        bucket.count = 0
        bucket.expires_at = now + timedelta(seconds=window_seconds)
    if bucket.count >= limit:
        return max(1, ceil((bucket.expires_at - now).total_seconds()))

    bucket.count += 1
    bucket.save(update_fields=("count", "expires_at"))

    # Reclaim a small batch of idle buckets without waiting for active requests.
    if randbelow(100) == 0:
        expired = list(
            AuthRateBucket.objects.select_for_update(skip_locked=True)
            .filter(expires_at__lte=now)
            .order_by("expires_at")
            .values_list("pk", flat=True)[:100]
        )
        if expired:
            AuthRateBucket.objects.filter(pk__in=expired).delete()
    return None


def limit_auth_attempts(scope):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            try:
                ip = ip_address(request.META.get("REMOTE_ADDR", ""))
            except ValueError:
                address = "unknown"
            else:
                address = str(getattr(ip, "ipv4_mapped", None) or ip)

            key = salted_hmac("trackpulse.auth-rate", f"{scope}:{address}", algorithm="sha256").hexdigest()
            wait = consume(key, *settings.AUTH_RATE_LIMITS[scope])
            if wait is not None:
                response = error_response(
                    "rate_limited", "Too many attempts. Try again later.", status=429
                )
                response.headers["Retry-After"] = str(wait)
                return response
            return view(request, *args, **kwargs)

        return wrapped

    return decorate
