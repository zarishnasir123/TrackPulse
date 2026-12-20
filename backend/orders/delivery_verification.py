import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from accounts.models import User
from tracking.geofence import validate_arrival

from .delivery_transitions import lock_rider_delivery, write_execution_transition
from .lifecycle import validate_transition
from .models import Delivery, DeliveryVerification


class VerificationError(Exception):
    def __init__(self, code, message, *, status=409, fields=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.fields = fields


def _proof_key():
    if not settings.TRACKPULSE_POD_SECRET:
        raise VerificationError("verification_unavailable", "Delivery verification is unavailable.", status=503)
    return settings.TRACKPULSE_POD_SECRET.encode()


@sensitive_variables("key", "otp", "message")
def _digest(key, delivery_id, verification_id, otp):
    message = f"trackpulse:pod:v1:{delivery_id}:{verification_id}:{otp}".encode("ascii")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _recent_failures(delivery, now):
    cutoff = now - timedelta(seconds=settings.TRACKPULSE_POD_RATE_WINDOW_SECONDS)
    return delivery.verifications.filter(last_failed_at__gt=cutoff).aggregate(total=Sum("failed_attempts"))["total"] or 0


def _attempt_limit():
    return VerificationError(
        "verification_attempt_limit", "Too many failed code attempts. Try again later.",
        status=429, fields={"remaining_attempts": ["0"]},
    )


@sensitive_variables("key", "otp", "verification")
def _new_otp(key, delivery, now):
    unexpired = list(delivery.verifications.filter(expires_at__gt=now).values_list("id", "code_digest"))
    for _ in range(8):
        otp = f"{secrets.randbelow(1_000_000):06d}"
        if all(not hmac.compare_digest(_digest(key, delivery.pk, identity, otp), digest)
               for identity, digest in unexpired):
            return otp
    raise VerificationError("verification_unavailable", "A new verification code could not be generated.", status=503)


@sensitive_variables("key", "otp", "verification")
@transaction.atomic
def generate_delivery_verification(delivery_id, *, actor):
    delivery = Delivery.objects.select_for_update(of=("self",)).get(
        pk=delivery_id, order__customer_id=actor.pk,
        order__customer__role=User.Role.CUSTOMER, order__customer__is_active=True,
    )
    if delivery.status != Delivery.Status.ARRIVED_AT_DROPOFF or delivery.assigned_rider_id is None:
        raise VerificationError("invalid_delivery_transition", "A code can be issued after arrival at drop-off.")

    key = _proof_key()
    now = timezone.now()
    cutoff = now - timedelta(seconds=settings.TRACKPULSE_POD_RATE_WINDOW_SECONDS)
    if _recent_failures(delivery, now) >= settings.TRACKPULSE_POD_MAX_ATTEMPTS:
        raise _attempt_limit()
    if delivery.verifications.filter(created_at__gt=cutoff).count() >= settings.TRACKPULSE_POD_GENERATION_LIMIT:
        raise VerificationError("verification_generation_limit", "Too many codes generated. Try again later.", status=429)

    pending = delivery.verifications.filter(status=DeliveryVerification.Status.PENDING)
    pending.filter(expires_at__lte=now).update(status=DeliveryVerification.Status.EXPIRED)
    pending.update(status=DeliveryVerification.Status.REVOKED)

    otp = _new_otp(key, delivery, now)
    verification_id = uuid4()
    verification = delivery.verifications.create(
        id=verification_id,
        code_digest=_digest(key, delivery.pk, verification_id, otp),
        expires_at=now + timedelta(seconds=settings.TRACKPULSE_POD_EXPIRY_SECONDS),
        max_attempts=settings.TRACKPULSE_POD_MAX_ATTEMPTS,
        created_at=now,
    )
    return verification, otp


@sensitive_variables("otp")
def complete_delivery(delivery_id, otp, *, actor, reading=None):
    if not isinstance(otp, str) or len(otp) != 6 or not (otp.isascii() and otp.isdigit()):
        raise ValueError("Expected a six-digit OTP string.")

    with transaction.atomic():
        result = _verify_locked_delivery(delivery_id, otp, actor, reading)
    # Incorrect guesses and expiry are persisted before reporting rejection.
    if isinstance(result, VerificationError):
        raise result
    return result


@sensitive_variables("key", "otp", "candidate", "verification")
def _verify_locked_delivery(delivery_id, otp, actor, reading):
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    if delivery.status == Delivery.Status.DELIVERED:
        raise VerificationError("verification_consumed", "This delivery has already been completed.")
    validate_transition(delivery.status, Delivery.Status.DELIVERED)

    key = _proof_key()
    now = timezone.now()
    recent_failures = _recent_failures(delivery, now)
    if recent_failures >= settings.TRACKPULSE_POD_MAX_ATTEMPTS:
        return _attempt_limit()
    verification = delivery.verifications.select_for_update().filter(status=DeliveryVerification.Status.PENDING).first()
    if verification is None:
        if delivery.verifications.filter(status=DeliveryVerification.Status.EXPIRED).exists():
            raise VerificationError("verification_expired", "The code has expired. Ask the customer for a new code.")
        raise VerificationError("verification_missing", "Ask the customer to generate a verification code.")
    if verification.expires_at <= now:
        verification.status = DeliveryVerification.Status.EXPIRED
        verification.save(update_fields=("status",))
        return VerificationError("verification_expired", "The code has expired. Ask the customer for a new code.")

    location = validate_arrival(rider, delivery, target="dropoff", now=now, reading=reading)
    candidate = _digest(key, delivery.pk, verification.pk, otp)
    if not hmac.compare_digest(candidate, verification.code_digest):
        verification.failed_attempts += 1
        verification.last_failed_at = now
        remaining = min(
            verification.max_attempts - verification.failed_attempts,
            settings.TRACKPULSE_POD_MAX_ATTEMPTS - recent_failures - 1,
        )
        if remaining <= 0:
            verification.status = DeliveryVerification.Status.LOCKED
        verification.save(update_fields=("failed_attempts", "last_failed_at", "status"))
        if remaining <= 0:
            return _attempt_limit()
        return VerificationError(
            "invalid_otp", "The verification code is incorrect.", fields={"remaining_attempts": [str(remaining)]},
        )

    verification.status = DeliveryVerification.Status.VERIFIED
    verification.verified_by = rider.user
    verification.verified_at = now
    verification.save(update_fields=("status", "verified_by", "verified_at"))
    write_execution_transition(
        delivery, rider, Delivery.Status.DELIVERED, now=now, latitude=location.latitude,
        longitude=location.longitude, metadata={**location.metadata, "verification_id": str(verification.pk)},
    )
    return delivery
