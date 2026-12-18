import logging
from datetime import timedelta
from functools import partial

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import RiderProfile
from orders.models import ACTIVE_DELIVERY_STATUSES, Delivery
from tracking.geo_distance import GeoDistanceService

from .models import DispatchAttempt, DispatchJob, RiderReservation
from .rider_search import eligible_locations


logger = logging.getLogger(__name__)

_RESERVATION_CONSTRAINT_CONFLICTS = {
    "unique_active_reservation_per_rider": "rider_already_reserved",
    "unique_active_reservation_per_job": "job_already_reserved",
}


class ReservationError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class ReservationNotFound(ReservationError):
    pass


class ReservationConflict(ReservationError):
    pass


def reserve_rider(dispatch_job_id, rider_id, *, claim_token=None):
    """Reserve the selected rider, or return a live reservation for the same pair."""
    try:
        with transaction.atomic():
            return _reserve_rider(dispatch_job_id, rider_id, claim_token=claim_token)
    except DispatchJob.DoesNotExist as exc:
        raise ReservationNotFound("job_not_found") from exc
    except Delivery.DoesNotExist as exc:
        raise ReservationConflict("delivery_not_dispatchable") from exc
    except RiderProfile.DoesNotExist as exc:
        raise ReservationNotFound("rider_not_found") from exc
    except IntegrityError as exc:
        cause = exc.__cause__
        if getattr(cause, "sqlstate", None) != "23505":
            raise
        diagnostics = getattr(cause, "diag", None)
        code = _RESERVATION_CONSTRAINT_CONFLICTS.get(getattr(diagnostics, "constraint_name", None))
        if code is None:
            raise
        logger.warning(
            "rider_reservation_conflict",
            extra={"dispatch_job_id": dispatch_job_id, "rider_profile_id": rider_id, "conflict_code": code},
        )
        raise ReservationConflict(code) from exc


def validate_worker_claim(job, claim_token, *, now):
    if (
        job.status != DispatchJob.Status.SEARCHING
        or job.claim_token != claim_token
        or job.lease_expires_at is None
        or job.lease_expires_at <= now
    ):
        raise ReservationConflict("claim_lost")


def _reserve_rider(dispatch_job_id, rider_id, *, claim_token):
    delivery_id = DispatchJob.objects.values_list("delivery_id", flat=True).get(pk=dispatch_job_id)
    # Match cancellation, manual retry and Phase 09 search finalization.
    delivery = Delivery.objects.select_for_update().get(pk=delivery_id)
    job = DispatchJob.objects.select_for_update().get(pk=dispatch_job_id, delivery_id=delivery.pk)
    rider = RiderProfile.objects.select_for_update().get(pk=rider_id)
    now = timezone.now()

    if (
        delivery.status != Delivery.Status.PLACED
        or delivery.assigned_rider_id is not None
        or delivery.assigned_at is not None
    ):
        raise ReservationConflict("delivery_not_dispatchable")
    if job.deadline_at <= now:
        raise ReservationConflict("dispatch_deadline_expired")
    if claim_token is not None:
        validate_worker_claim(job, claim_token, now=now)
    elif job.status not in (DispatchJob.Status.CANDIDATE_READY, DispatchJob.Status.WAITING_FOR_RESPONSE):
        raise ReservationConflict("job_not_candidate_ready")

    active = RiderReservation.objects.filter(status=RiderReservation.Status.ACTIVE)
    existing = active.filter(dispatch_job=job).first()
    if existing is not None:
        if claim_token is not None:
            raise ReservationConflict("job_already_reserved")
        if existing.expires_at <= now:
            raise ReservationConflict("reservation_expired")
        if existing.rider_id == rider.pk:
            return existing
        raise ReservationConflict("job_already_reserved")
    if claim_token is None and job.status != DispatchJob.Status.CANDIDATE_READY:
        raise ReservationConflict("job_not_candidate_ready")
    if active.filter(rider=rider).exists():
        raise ReservationConflict("rider_already_reserved")
    if Delivery.objects.filter(assigned_rider=rider, status__in=ACTIVE_DELIVERY_STATUSES).exists():
        raise ReservationConflict("rider_has_active_delivery")

    _validate_candidate(delivery, job, rider, now)
    expires_at = min(now + timedelta(seconds=settings.TRACKPULSE_RIDER_RESERVATION_SECONDS), job.deadline_at)
    reservation = RiderReservation.objects.create(
        rider=rider, dispatch_job=job, reserved_at=now, expires_at=expires_at,
    )
    rider.availability_status = RiderProfile.AvailabilityStatus.RESERVED
    rider.save(update_fields=("availability_status", "updated_at"))
    transaction.on_commit(
        partial(
            logger.info,
            "rider_reservation_created",
            extra={
                "dispatch_job_id": job.pk,
                "rider_profile_id": rider.pk,
                "reservation_id": str(reservation.pk),
            },
        ),
        robust=True,
    )
    return reservation


def _validate_candidate(delivery, job, rider, now):
    attempt = job.attempts.order_by("-attempt_number").first()
    if (
        attempt is None
        or attempt.outcome != DispatchAttempt.Outcome.CANDIDATE_READY
        or attempt.selected_rider_id != rider.pk
    ):
        raise ReservationConflict("rider_not_selected")

    location = eligible_locations(now).filter(rider=rider).values_list("latitude", "longitude").first()
    if location is None:
        raise ReservationConflict("rider_not_eligible")

    order = delivery.order
    pickup = (float(order.pickup_latitude), float(order.pickup_longitude))
    rider_location = tuple(map(float, location))
    if GeoDistanceService.distance_km(pickup, rider_location) > float(attempt.search_radius_km):
        raise ReservationConflict("rider_outside_search_radius")
