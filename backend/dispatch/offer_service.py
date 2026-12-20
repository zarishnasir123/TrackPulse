import logging
from functools import partial

from django.db import transaction
from django.utils import timezone

from events.factory import build_assignment_offered_event
from events.services import save_to_outbox

from .models import DeliveryOffer, DispatchJob
from .reservation_service import ReservationConflict, reserve_rider, validate_worker_claim
from .services import set_job_state


logger = logging.getLogger(__name__)


@transaction.atomic
def create_dispatch_offer(
    dispatch_job_id, rider_id, *, pickup_distance_km, estimated_duration_seconds, claim_token=None
):
    """Create a pending offer for the selected rider using the worker's route result."""
    reservation = reserve_rider(dispatch_job_id, rider_id, claim_token=claim_token)
    job = reservation.dispatch_job
    offer = DeliveryOffer.objects.filter(reservation=reservation).first()
    now = timezone.now()
    if claim_token is not None:
        validate_worker_claim(job, claim_token, now=now)
    if job.deadline_at <= now:
        raise ReservationConflict("dispatch_deadline_expired")
    if reservation.expires_at <= now:
        raise ReservationConflict("reservation_expired")
    if offer is not None:
        if offer.status != DeliveryOffer.Status.PENDING or offer.expires_at <= now:
            raise ReservationConflict("offer_not_pending")
        return offer

    if claim_token is None and job.status != DispatchJob.Status.CANDIDATE_READY:
        raise ReservationConflict("job_not_candidate_ready")
    offer = DeliveryOffer.objects.create(
        reservation=reservation,
        pickup_distance_km=pickup_distance_km,
        estimated_duration_seconds=estimated_duration_seconds,
        offered_at=reservation.reserved_at,
        expires_at=reservation.expires_at,
    )
    set_job_state(job, DispatchJob.Status.WAITING_FOR_RESPONSE)
    save_to_outbox(build_assignment_offered_event(offer))
    transaction.on_commit(
        partial(logger.info, "delivery_offer_created", extra={
            "dispatch_job_id": job.pk,
            "rider_profile_id": rider_id,
            "reservation_id": str(reservation.pk),
            "offer_id": str(offer.pk),
        }),
        robust=True,
    )
    return offer
