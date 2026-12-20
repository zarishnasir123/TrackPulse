from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from tracking.geofence import validate_arrival

from .delivery_transitions import (
    lock_rider_delivery,
    repeated_execution_event,
    transition_delivery,
    write_execution_transition,
)
from .delivery_verification import complete_delivery
from .lifecycle import ASSIGNED_EXECUTION_STATUSES, DeliveryStatus, next_execution_status, validate_transition


DELIVERY_ACTION_TARGETS = {
    "start-pickup": DeliveryStatus.EN_ROUTE_TO_PICKUP,
    "arrive-pickup": DeliveryStatus.ARRIVED_AT_PICKUP,
    "confirm-pickup": DeliveryStatus.PICKED_UP,
    "start-transit": DeliveryStatus.IN_TRANSIT,
    "arrive-dropoff": DeliveryStatus.ARRIVED_AT_DROPOFF,
    "complete": DeliveryStatus.DELIVERED,
}

_ARRIVAL_TARGETS = {"arrive-pickup": "pickup", "arrive-dropoff": "dropoff"}


def available_delivery_actions(status):
    next_status = next_execution_status(status)
    actions = [action for action, target in DELIVERY_ACTION_TARGETS.items() if target == next_status]
    if status in ASSIGNED_EXECUTION_STATUSES:
        actions.append("report-exception")
    elif status == DeliveryStatus.RETURN_REQUIRED:
        actions.append("start-return")
    elif status == DeliveryStatus.RETURNING:
        actions.append("confirm-return")
    return actions


@sensitive_variables("otp")
def execute_delivery_action(delivery_id, action, *, actor, otp=None, reading=None):
    if action == "complete":
        return complete_delivery(delivery_id, otp, actor=actor, reading=reading), None
    status = DELIVERY_ACTION_TARGETS[action]
    if action in _ARRIVAL_TARGETS:
        return _confirm_arrival(
            delivery_id, status, target=_ARRIVAL_TARGETS[action], actor=actor, reading=reading,
        )
    return transition_delivery(delivery_id, status, actor=actor), None


@transaction.atomic
def _confirm_arrival(delivery_id, status, *, target, actor, reading):
    delivery, rider = lock_rider_delivery(delivery_id, actor)
    replay = repeated_execution_event(delivery, rider, status)
    if replay:
        return delivery, replay.metadata.get("distance_meters")
    validate_transition(delivery.status, status)

    now = timezone.now()
    location = validate_arrival(rider, delivery, target=target, now=now, reading=reading)
    write_execution_transition(
        delivery, rider, status, now=now, latitude=location.latitude,
        longitude=location.longitude, metadata=location.metadata,
    )
    return delivery, location.metadata["distance_meters"]
