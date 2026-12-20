import logging
from functools import partial

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.services import cancel_delivery_dispatch, enqueue_delivery
from events.factory import build_order_cancelled_event
from events.services import save_to_outbox
from tracking.geofence import validate_arrival

from .delivery_transitions import (
    append_delivery_history,
    close_rider_assignment,
    lock_rider_delivery,
    release_rider_capacity,
)
from .lifecycle import (
    ASSIGNED_EXECUTION_STATUSES,
    PRE_PICKUP_STATUSES,
    can_cancel_delivery,
    validate_exception_transition,
)
from .models import Delivery, DeliveryAssignmentHistory, DeliveryException, DeliveryVerification


logger = logging.getLogger(__name__)


class DeliveryConflict(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _can_cancel(delivery):
    return can_cancel_delivery(
        delivery.status, picked_up_at=delivery.picked_up_at,
        assigned_rider_id=delivery.assigned_rider_id, assigned_at=delivery.assigned_at,
    )


def _change_status(delivery, status, *, now, actor, reason="", location=None, metadata=None, **fields):
    previous = delivery.status
    validate_exception_transition(previous, status)
    delivery.status = status
    for name, value in fields.items():
        setattr(delivery, name, value)
    delivery.save(update_fields=("status", *fields))
    audit_metadata = {} if metadata is None else metadata
    if location is not None:
        audit_metadata = {**audit_metadata, **location.metadata}
    append_delivery_history(
        delivery, previous, source=actor.role, actor=actor, occurred_at=now, reason=reason,
        latitude=None if location is None else location.latitude,
        longitude=None if location is None else location.longitude,
        metadata=audit_metadata,
    )
    transaction.on_commit(
        partial(logger.info, "delivery_exception_transition", extra={
            "delivery_id": delivery.pk, "previous_status": previous, "new_status": status,
            "exception_id": audit_metadata.get("exception_id"),
            "resolution_action": audit_metadata.get("resolution_action"),
        }),
        robust=True,
    )
    return delivery


def _revoke_pending_proof(delivery, now):
    pending = delivery.verifications.filter(status=DeliveryVerification.Status.PENDING)
    pending.filter(expires_at__lte=now).update(status=DeliveryVerification.Status.EXPIRED)
    pending.update(status=DeliveryVerification.Status.REVOKED)


def _close_exception(exception, action, *, actor, now, reason):
    exception.resolution_status = DeliveryException.Status.RESOLVED
    exception.resolution_action = action
    exception.resolution_reason = reason
    exception.resolved_by = actor
    exception.resolved_at = now
    exception.save(update_fields=(
        "resolution_status", "resolution_action", "resolution_reason", "resolved_by", "resolved_at",
    ))


@transaction.atomic
def cancel_customer_delivery(delivery_id, *, actor, reason="", allow_replay=True):
    delivery = Delivery.objects.select_for_update(of=("self",)).get(
        pk=delivery_id, order__customer_id=actor.pk,
        order__customer__role=User.Role.CUSTOMER, order__customer__is_active=True,
    )
    if delivery.status == Delivery.Status.CANCELLED and allow_replay:
        return delivery
    if not _can_cancel(delivery):
        raise DeliveryConflict("order_not_cancellable", "Only deliveries awaiting parcel pickup can be cancelled.")

    now = timezone.now()
    metadata = {}
    # A live dispatch job can only exist before assignment. This helper leaves
    # every settled dispatch cycle untouched.
    cancel_delivery_dispatch(delivery)
    rider = None
    if delivery.assigned_rider_id is not None:
        rider = RiderProfile.objects.select_for_update().get(pk=delivery.assigned_rider_id)
    if delivery.status == Delivery.Status.DELIVERY_EXCEPTION:
        exception = delivery.exceptions.select_for_update().get(resolution_status=DeliveryException.Status.OPEN)
        _close_exception(exception, DeliveryException.Action.CANCEL, actor=actor, now=now, reason=reason)
        metadata = {"exception_id": exception.pk, "resolution_action": exception.resolution_action}

    _revoke_pending_proof(delivery, now)
    _change_status(
        delivery, Delivery.Status.CANCELLED, now=now, actor=actor, reason=reason,
        metadata=metadata, cancelled_at=now,
    )
    if rider is not None:
        close_rider_assignment(delivery, rider, DeliveryAssignmentHistory.EndReason.CANCELLED, now=now)
        release_rider_capacity(rider)
    save_to_outbox(build_order_cancelled_event(delivery.order))
    return delivery


@transaction.atomic
def report_delivery_exception(delivery_id, *, actor, reason_code, description=""):
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    if reason_code not in DeliveryException.Reason.values:
        raise ValueError("Unknown delivery exception reason.")
    if delivery.status == Delivery.Status.DELIVERY_EXCEPTION:
        current = delivery.exceptions.select_for_update().get(resolution_status=DeliveryException.Status.OPEN)
        if (current.reported_by_id, current.reason_code, current.description) == (actor.pk, reason_code, description):
            return delivery, current
        raise DeliveryConflict("delivery_exception_open", "This delivery already has an open exception.")
    if delivery.status not in ASSIGNED_EXECUTION_STATUSES:
        raise DeliveryConflict("invalid_delivery_transition", "This delivery cannot accept an exception report.")

    now = timezone.now()
    exception = delivery.exceptions.create(
        reported_by=rider.user, reason_code=reason_code, description=description,
        status_at_report=delivery.status, reported_at=now,
    )
    _revoke_pending_proof(delivery, now)
    if reason_code == DeliveryException.Reason.RIDER_BREAKDOWN and rider.is_online:
        rider.is_online = False
        rider.save(update_fields=("is_online", "updated_at"))
    _change_status(
        delivery, Delivery.Status.DELIVERY_EXCEPTION, now=now, actor=rider.user,
        reason=reason_code, metadata={"exception_id": exception.pk},
    )
    return delivery, exception


def available_resolutions(exception):
    if exception.resolution_status != DeliveryException.Status.OPEN:
        return []
    action = DeliveryException.Action
    if exception.status_at_report in PRE_PICKUP_STATUSES:
        return [action.REDISPATCH, action.RESUME]
    return [action.RESUME, action.RETURN]


def serialize_delivery_exception(exception):
    return {
        "id": exception.pk,
        "delivery_id": exception.delivery_id,
        "order_id": exception.delivery.order_id,
        "reported_by_id": exception.reported_by_id,
        "reported_by_name": exception.reported_by.username,
        "reason_code": exception.reason_code,
        "description": exception.description,
        "status_at_report": exception.status_at_report,
        "resolution_status": exception.resolution_status,
        "resolution_action": exception.resolution_action,
        "resolution_reason": exception.resolution_reason,
        "resolved_by_id": exception.resolved_by_id,
        "reported_at": exception.reported_at,
        "resolved_at": exception.resolved_at,
        "available_actions": available_resolutions(exception),
    }


@transaction.atomic
def resolve_delivery_exception(exception_id, *, actor, action, reason=""):
    if not User.objects.filter(pk=actor.pk, is_active=True, role=User.Role.DISPATCHER).exists():
        raise PermissionDenied("Only an active dispatcher can resolve a delivery exception.")
    delivery_id = DeliveryException.objects.values_list("delivery_id", flat=True).get(pk=exception_id)
    delivery = Delivery.objects.select_for_update().get(pk=delivery_id)
    exception = DeliveryException.objects.select_for_update().get(pk=exception_id)
    if exception.resolution_status == DeliveryException.Status.RESOLVED:
        if exception.resolution_action == action:
            return delivery, exception
        raise DeliveryConflict("delivery_exception_resolved", "This delivery exception has already been resolved.")
    if delivery.status != Delivery.Status.DELIVERY_EXCEPTION or action not in available_resolutions(exception):
        raise DeliveryConflict("invalid_exception_resolution", "This resolution is unavailable for the delivery state.")
    if (action == DeliveryException.Action.REDISPATCH and delivery.picked_up_at is not None) or (
        action == DeliveryException.Action.RETURN and delivery.picked_up_at is None
    ):
        raise DeliveryConflict("invalid_exception_resolution", "This resolution conflicts with parcel custody.")

    now = timezone.now()
    metadata = {"exception_id": exception.pk, "resolution_action": action}
    fields = {}
    if action == DeliveryException.Action.REDISPATCH:
        rider = RiderProfile.objects.select_for_update().get(pk=delivery.assigned_rider_id)
        close_rider_assignment(delivery, rider, DeliveryAssignmentHistory.EndReason.REASSIGNED, now=now)
        status = Delivery.Status.PLACED
        fields = {"assigned_rider": None, "assigned_at": None}
    elif action == DeliveryException.Action.RETURN:
        status = Delivery.Status.RETURN_REQUIRED
    else:
        status = {
            Delivery.Status.ARRIVED_AT_DROPOFF: Delivery.Status.IN_TRANSIT,
            Delivery.Status.ARRIVED_AT_PICKUP: Delivery.Status.EN_ROUTE_TO_PICKUP,
        }.get(exception.status_at_report, exception.status_at_report)
    _close_exception(exception, action, actor=actor, now=now, reason=reason)
    _change_status(delivery, status, now=now, actor=actor, reason=reason, metadata=metadata, **fields)
    if action == DeliveryException.Action.REDISPATCH:
        release_rider_capacity(rider)
        enqueue_delivery(delivery, now=now)
    return delivery, exception


@transaction.atomic
def start_delivery_return(delivery_id, *, actor):
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    if delivery.status == Delivery.Status.RETURNING:
        return delivery
    return _change_status(delivery, Delivery.Status.RETURNING, now=timezone.now(), actor=rider.user)


@transaction.atomic
def confirm_delivery_return(delivery_id, *, actor, handover_confirmed, reading=None):
    if handover_confirmed is not True:
        raise ValueError("Parcel handover must be confirmed.")
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    if delivery.status == Delivery.Status.RETURNED:
        event = delivery.status_history.get(new_status=Delivery.Status.RETURNED)
        return delivery, event.metadata["distance_meters"]
    validate_exception_transition(delivery.status, Delivery.Status.RETURNED)

    now = timezone.now()
    location = validate_arrival(rider, delivery, target="pickup", now=now, reading=reading)
    _change_status(
        delivery, Delivery.Status.RETURNED, now=now, actor=rider.user, location=location,
        metadata={"handover_confirmed": True}, returned_at=now,
    )
    close_rider_assignment(delivery, rider, DeliveryAssignmentHistory.EndReason.RETURNED, now=now)
    release_rider_capacity(rider)
    return delivery, location.metadata["distance_meters"]
