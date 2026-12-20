import logging
from dataclasses import dataclass
from functools import partial

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import RiderProfile
from events.factory import build_delivery_assigned_event
from events.services import save_to_outbox
from orders.delivery_transitions import append_delivery_history
from orders.models import ACTIVE_DELIVERY_STATUSES, Delivery, DeliveryStatusHistory

from .models import DeliveryOffer, DispatchJob, RiderReservation
from .rider_search import eligible_locations
from .services import cancel_locked_job, schedule_dispatch_retry, set_job_state


logger = logging.getLogger(__name__)
_RESPONSE_STATES = (DispatchJob.Status.WAITING_FOR_RESPONSE, DispatchJob.Status.CANDIDATE_READY)
_SETTLED_ASSIGNMENT_STATES = (*ACTIVE_DELIVERY_STATUSES, Delivery.Status.DELIVERED, Delivery.Status.RETURNED, Delivery.Status.CANCELLED)


class OfferNotFound(Exception):
    pass


class OfferConflict(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class _LockedReservation:
    delivery: Delivery
    job: DispatchJob
    rider: RiderProfile
    reservation: RiderReservation
    offer: DeliveryOffer | None


def _lock_reservation(reservation_id, *, rider_id=None):
    queryset = RiderReservation.objects.filter(pk=reservation_id)
    if rider_id is not None:
        queryset = queryset.filter(rider_id=rider_id)
    references = queryset.values_list("dispatch_job_id", "dispatch_job__delivery_id", "rider_id").first()
    if references is None:
        raise OfferNotFound()

    job_id, delivery_id, owner_id = references
    # Match Phase 09 finalization and customer cancellation before locking offer resources.
    delivery = Delivery.objects.select_for_update().filter(pk=delivery_id).first()
    job = DispatchJob.objects.select_for_update().filter(pk=job_id, delivery_id=delivery_id).first()
    rider = RiderProfile.objects.select_for_update().filter(pk=owner_id).first()
    reservation = queryset.select_for_update().filter(dispatch_job_id=job_id, rider_id=owner_id).first()
    if delivery is None or job is None or rider is None or reservation is None:
        raise OfferNotFound()
    offer = DeliveryOffer.objects.select_for_update().filter(reservation=reservation).first()
    return _LockedReservation(delivery, job, rider, reservation, offer)


def _lock_rider_offer(offer_id, rider_id):
    reference = DeliveryOffer.objects.filter(
        pk=offer_id, reservation__rider_id=rider_id,
    ).values_list("pk", "reservation_id").first()
    if reference is None:
        raise OfferNotFound()
    expected_offer_id, reservation_id = reference
    resources = _lock_reservation(reservation_id, rider_id=rider_id)
    if resources.offer is None or resources.offer.pk != expected_offer_id:
        raise OfferNotFound()
    return resources


def _delivery_is_unassigned(delivery):
    return (
        delivery.status == Delivery.Status.PLACED
        and delivery.assigned_rider_id is None
        and delivery.assigned_at is None
    )


def _validate_response(resources, now):
    if resources.offer.status != DeliveryOffer.Status.PENDING:
        raise OfferConflict("offer_not_pending")
    if resources.offer.expires_at <= now:
        raise OfferConflict("offer_expired")
    if resources.reservation.status != RiderReservation.Status.ACTIVE:
        raise OfferConflict("reservation_not_active")
    if resources.reservation.expires_at <= now:
        raise OfferConflict("reservation_expired")
    if not _delivery_is_unassigned(resources.delivery):
        raise OfferConflict("delivery_not_dispatchable")
    if resources.job.status != DispatchJob.Status.WAITING_FOR_RESPONSE:
        raise OfferConflict("job_not_waiting_for_response")


def _rider_has_active_delivery(rider):
    return Delivery.objects.filter(assigned_rider=rider, status__in=ACTIVE_DELIVERY_STATUSES).exists()


def _log_transition(event, resources):
    transaction.on_commit(
        partial(logger.info, event, extra={
            "dispatch_job_id": resources.job.pk,
            "rider_profile_id": resources.rider.pk,
            "reservation_id": str(resources.reservation.pk),
            "offer_id": str(resources.offer.pk) if resources.offer is not None else None,
        }),
        robust=True,
    )


def accept_offer(offer_id, *, rider_id):
    try:
        with transaction.atomic():
            resources = _lock_rider_offer(offer_id, rider_id)
            return _accept_locked_offer(resources, timezone.now())
    except IntegrityError as exc:
        cause = exc.__cause__
        if (
            getattr(cause, "sqlstate", None) == "23505"
            and getattr(getattr(cause, "diag", None), "constraint_name", None) == "unique_active_delivery_per_rider"
        ):
            raise OfferConflict("rider_has_active_delivery") from exc
        raise


def _accept_locked_offer(resources, now):
    delivery, job, rider, reservation, offer = (
        resources.delivery, resources.job, resources.rider, resources.reservation, resources.offer
    )
    if offer.status == DeliveryOffer.Status.ACCEPTED:
        if (
            reservation.status == RiderReservation.Status.CONSUMED
            and job.status == DispatchJob.Status.ASSIGNED
            and delivery.status in _SETTLED_ASSIGNMENT_STATES
            and delivery.assigned_rider_id == rider.pk
            and delivery.assigned_at == offer.responded_at == reservation.released_at
        ):
            return offer
        raise OfferConflict("assignment_inconsistent")

    _validate_response(resources, now)
    if job.deadline_at <= now:
        raise OfferConflict("dispatch_deadline_expired")
    if not eligible_locations(now, availability=RiderProfile.AvailabilityStatus.RESERVED).filter(rider=rider).exists():
        raise OfferConflict("rider_not_eligible")
    if _rider_has_active_delivery(rider):
        raise OfferConflict("rider_has_active_delivery")

    delivery.assigned_rider = rider
    delivery.assigned_at = now
    delivery.status = Delivery.Status.ASSIGNED
    delivery.save(update_fields=("assigned_rider", "assigned_at", "status"))
    try:
        append_delivery_history(
            delivery, Delivery.Status.PLACED, source=DeliveryStatusHistory.Source.RIDER,
            actor=rider.user, occurred_at=now,
        )
    except PermissionDenied as exc:
        raise OfferConflict("rider_not_eligible") from exc
    rider.availability_status = RiderProfile.AvailabilityStatus.BUSY
    rider.save(update_fields=("availability_status", "updated_at"))
    reservation.status = RiderReservation.Status.CONSUMED
    reservation.released_at = now
    reservation.save(update_fields=("status", "released_at", "updated_at"))
    offer.status = DeliveryOffer.Status.ACCEPTED
    offer.responded_at = now
    offer.save(update_fields=("status", "responded_at"))
    delivery.assignment_history.create(rider=rider, dispatch_job=job, assigned_at=now)
    set_job_state(job, DispatchJob.Status.ASSIGNED)
    save_to_outbox(build_delivery_assigned_event(delivery))
    _log_transition("delivery_offer_accepted", resources)
    return offer


@transaction.atomic
def reject_offer(offer_id, *, rider_id, reason=""):
    resources = _lock_rider_offer(offer_id, rider_id)
    offer, reservation = resources.offer, resources.reservation
    if offer.status == DeliveryOffer.Status.REJECTED:
        if reservation.status == RiderReservation.Status.RELEASED and reservation.release_reason == "RIDER_REJECTED":
            return offer
        raise OfferConflict("rejection_inconsistent")

    now = timezone.now()
    _validate_response(resources, now)
    offer.status = DeliveryOffer.Status.REJECTED
    offer.rejection_reason = reason
    offer.responded_at = now
    offer.save(update_fields=("status", "rejection_reason", "responded_at"))
    _release_reservation(resources, RiderReservation.Status.RELEASED, "RIDER_REJECTED", now)
    _resume_dispatch(resources, now)
    _log_transition("delivery_offer_rejected", resources)
    return offer


def _release_reservation(resources, status, reason, now):
    reservation, rider = resources.reservation, resources.rider
    if reservation.status != RiderReservation.Status.ACTIVE:
        return False

    reservation.status = status
    reservation.release_reason = reason
    reservation.released_at = now
    reservation.save(update_fields=("status", "release_reason", "released_at", "updated_at"))

    if rider.availability_status == RiderProfile.AvailabilityStatus.RESERVED:
        if _rider_has_active_delivery(rider):
            rider.availability_status = RiderProfile.AvailabilityStatus.BUSY
        elif not RiderReservation.objects.filter(rider=rider, status=RiderReservation.Status.ACTIVE).exists():
            # Availability tracks capacity. Offline riders remain offline and cannot be shortlisted.
            rider.availability_status = RiderProfile.AvailabilityStatus.AVAILABLE
        else:
            return True
        rider.save(update_fields=("availability_status", "updated_at"))
    return True


def _resume_dispatch(resources, now):
    if resources.job.status not in _RESPONSE_STATES:
        return
    if _delivery_is_unassigned(resources.delivery):
        schedule_dispatch_retry(resources.job, now=now)
    elif resources.delivery.status == Delivery.Status.CANCELLED:
        cancel_locked_job(resources.job, now=now)


@transaction.atomic
def expire_due_reservation(reservation_id):
    """Close a timed-out pending offer or recover its orphaned reservation."""
    try:
        resources = _lock_reservation(reservation_id)
    except OfferNotFound:
        return False

    now = timezone.now()
    reservation, offer = resources.reservation, resources.offer
    pending = offer is not None and offer.status == DeliveryOffer.Status.PENDING
    reservation_due = reservation.status == RiderReservation.Status.ACTIVE and reservation.expires_at <= now
    offer_due = pending and offer.expires_at <= now
    if not reservation_due and not offer_due:
        return False

    if pending:
        offer.status = DeliveryOffer.Status.EXPIRED
        offer.save(update_fields=("status",))
    status = RiderReservation.Status.EXPIRED if reservation_due else RiderReservation.Status.RELEASED
    released = _release_reservation(resources, status, "OFFER_EXPIRED", now)
    if released or not resources.job.reservations.filter(status=RiderReservation.Status.ACTIVE).exists():
        _resume_dispatch(resources, now)
    _log_transition("delivery_offer_expired" if pending else "rider_reservation_recovered", resources)
    return True


def cancel_job_offers(job, *, now):
    """Close offers and holds after the caller has locked the delivery and job."""
    reservation_ids = list(
        job.reservations.filter(Q(status=RiderReservation.Status.ACTIVE) | Q(offer__status=DeliveryOffer.Status.PENDING))
        .order_by("rider_id", "pk").values_list("pk", flat=True)
    )
    for reservation_id in reservation_ids:
        try:
            resources = _lock_reservation(reservation_id)
        except OfferNotFound:
            continue
        offer = resources.offer
        if offer is not None and offer.status == DeliveryOffer.Status.PENDING:
            offer.status = DeliveryOffer.Status.CANCELLED
            offer.save(update_fields=("status",))
        _release_reservation(resources, RiderReservation.Status.RELEASED, "DELIVERY_CANCELLED", now)
        _log_transition("delivery_offer_cancelled", resources)
