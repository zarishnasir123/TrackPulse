from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.models import RiderProfile, User
from events.factory import build_delivery_delivered_event, build_delivery_picked_up_event
from events.services import save_to_outbox

from .lifecycle import ACTIVE_DELIVERY_STATUSES, EXECUTION_TARGET_STATUSES, validate_transition
from .models import Delivery, DeliveryAssignmentHistory, DeliveryStatusHistory


def append_delivery_history(
    delivery, previous_status, *, source, actor=None, occurred_at,
    latitude=None, longitude=None, reason="", metadata=None,
):
    """Append an event for a delivery created or locked by the calling transaction."""
    if source == DeliveryStatusHistory.Source.SYSTEM:
        if actor is not None:
            raise PermissionDenied("A system event cannot be attributed to a user.")
    elif (
        source not in DeliveryStatusHistory.Source.values
        or actor is None
        or actor.pk is None
        or not actor.is_active
        or actor.role != source
    ):
        raise PermissionDenied("The audit source must match an active actor's role.")

    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("Delivery history metadata must be an object.")

    return DeliveryStatusHistory.objects.create(
        delivery=delivery,
        previous_status=previous_status,
        new_status=delivery.status,
        actor=actor,
        source=source,
        latitude=latitude,
        longitude=longitude,
        reason=reason,
        metadata={} if metadata is None else metadata,
        created_at=occurred_at,
    )


def lock_rider_delivery(delivery_id, actor):
    """Lock the delivery before its assigned rider, following dispatch lock order."""
    delivery = Delivery.objects.select_for_update().get(pk=delivery_id)
    rider = (
        RiderProfile.objects.select_for_update(of=("self",))
        .select_related("user")
        .filter(
            pk=delivery.assigned_rider_id, user_id=getattr(actor, "pk", None),
            user__role=User.Role.RIDER, user__is_active=True,
        )
        .first()
    )
    if rider is None:
        raise PermissionDenied("Only the active assigned rider can advance this delivery.")
    return delivery, rider


def repeated_execution_event(delivery, rider, new_status):
    if delivery.status != new_status or new_status not in EXECUTION_TARGET_STATUSES:
        return None
    latest = delivery.status_history.order_by("-id").first()
    if latest and (latest.new_status, latest.actor_id, latest.source) == (
        new_status, rider.user_id, DeliveryStatusHistory.Source.RIDER,
    ):
        return latest
    return None


def write_execution_transition(
    delivery, rider, new_status, *, now, latitude=None, longitude=None, reason="", metadata=None,
):
    """Write a validated transition while the caller holds the delivery and rider locks."""
    previous_status = delivery.status
    delivery.status = new_status
    updated_fields = ["status"]
    if new_status == Delivery.Status.PICKED_UP:
        delivery.picked_up_at = now
        updated_fields.append("picked_up_at")
    elif new_status == Delivery.Status.DELIVERED:
        delivery.delivered_at = now
        updated_fields.append("delivered_at")
    delivery.save(update_fields=updated_fields)

    append_delivery_history(
        delivery, previous_status, source=DeliveryStatusHistory.Source.RIDER, actor=rider.user, occurred_at=now,
        latitude=latitude, longitude=longitude, reason=reason, metadata=metadata,
    )

    if new_status == Delivery.Status.PICKED_UP:
        save_to_outbox(build_delivery_picked_up_event(delivery))
    elif new_status == Delivery.Status.DELIVERED:
        close_rider_assignment(delivery, rider, DeliveryAssignmentHistory.EndReason.COMPLETED, now=now)
        release_rider_capacity(rider)
        save_to_outbox(build_delivery_delivered_event(delivery))

    return delivery


@transaction.atomic
def transition_delivery(
    delivery_id, new_status, *, actor, latitude=None, longitude=None, reason="", metadata=None,
):
    """Apply a delivery execution step for the currently assigned, active rider."""
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    if repeated_execution_event(delivery, rider, new_status):
        return delivery
    validate_transition(delivery.status, new_status)
    return write_execution_transition(
        delivery, rider, new_status, now=timezone.now(), latitude=latitude,
        longitude=longitude, reason=reason, metadata=metadata,
    )


def close_rider_assignment(delivery, rider, reason, *, now):
    history = delivery.assignment_history.filter(ended_at__isnull=True, rider=rider)
    if history.update(ended_at=now, end_reason=reason):
        return
    # Legacy assignments predate the history table.
    if delivery.assigned_at is not None:
        delivery.assignment_history.create(rider=rider, assigned_at=delivery.assigned_at, ended_at=now, end_reason=reason)


def release_rider_capacity(rider):
    from dispatch.models import RiderReservation

    if rider.availability_status != RiderProfile.AvailabilityStatus.BUSY:
        return
    if rider.assigned_deliveries.filter(status__in=ACTIVE_DELIVERY_STATUSES).exists():
        return
    if rider.reservations.filter(status=RiderReservation.Status.ACTIVE).exists():
        return
    # Capacity and online eligibility are independent. An offline rider stays offline.
    rider.availability_status = RiderProfile.AvailabilityStatus.AVAILABLE
    rider.save(update_fields=("availability_status", "updated_at"))
