from django.db import models


class DeliveryStatus(models.TextChoices):
    PLACED = "PLACED", "Placed"
    ASSIGNED = "ASSIGNED", "Assigned"
    EN_ROUTE_TO_PICKUP = "EN_ROUTE_TO_PICKUP", "En route to pickup"
    ARRIVED_AT_PICKUP = "ARRIVED_AT_PICKUP", "Arrived at pickup"
    PICKED_UP = "PICKED_UP", "Picked up"
    IN_TRANSIT = "IN_TRANSIT", "In transit"
    ARRIVED_AT_DROPOFF = "ARRIVED_AT_DROPOFF", "Arrived at drop-off"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"
    DELIVERY_EXCEPTION = "DELIVERY_EXCEPTION", "Delivery exception"
    RETURN_REQUIRED = "RETURN_REQUIRED", "Return required"
    RETURNING = "RETURNING", "Returning to pickup"
    RETURNED = "RETURNED", "Returned"


_NEXT_EXECUTION_STATUS = {
    DeliveryStatus.ASSIGNED: DeliveryStatus.EN_ROUTE_TO_PICKUP,
    DeliveryStatus.EN_ROUTE_TO_PICKUP: DeliveryStatus.ARRIVED_AT_PICKUP,
    DeliveryStatus.ARRIVED_AT_PICKUP: DeliveryStatus.PICKED_UP,
    DeliveryStatus.PICKED_UP: DeliveryStatus.IN_TRANSIT,
    DeliveryStatus.IN_TRANSIT: DeliveryStatus.ARRIVED_AT_DROPOFF,
    DeliveryStatus.ARRIVED_AT_DROPOFF: DeliveryStatus.DELIVERED,
    DeliveryStatus.DELIVERED: None,
}

ASSIGNED_EXECUTION_STATUSES = tuple(
    status for status, next_status in _NEXT_EXECUTION_STATUS.items() if next_status is not None
)
PRE_PICKUP_STATUSES = (
    DeliveryStatus.ASSIGNED, DeliveryStatus.EN_ROUTE_TO_PICKUP, DeliveryStatus.ARRIVED_AT_PICKUP,
)
ACTIVE_DELIVERY_STATUSES = (
    *ASSIGNED_EXECUTION_STATUSES, DeliveryStatus.DELIVERY_EXCEPTION,
    DeliveryStatus.RETURN_REQUIRED, DeliveryStatus.RETURNING,
)
FINISHED_DELIVERY_STATUSES = (DeliveryStatus.DELIVERED, DeliveryStatus.CANCELLED, DeliveryStatus.RETURNED)
EXCEPTION_TRANSITIONS = {
    DeliveryStatus.PLACED: {DeliveryStatus.CANCELLED},
    **{
        status: {DeliveryStatus.DELIVERY_EXCEPTION, DeliveryStatus.CANCELLED}
        for status in PRE_PICKUP_STATUSES
    },
    **{
        status: {DeliveryStatus.DELIVERY_EXCEPTION}
        for status in ASSIGNED_EXECUTION_STATUSES if status not in PRE_PICKUP_STATUSES
    },
    DeliveryStatus.DELIVERY_EXCEPTION: {
        DeliveryStatus.PLACED, DeliveryStatus.CANCELLED, DeliveryStatus.RETURN_REQUIRED,
        DeliveryStatus.ASSIGNED, DeliveryStatus.EN_ROUTE_TO_PICKUP,
        DeliveryStatus.PICKED_UP, DeliveryStatus.IN_TRANSIT,
    },
    DeliveryStatus.RETURN_REQUIRED: {DeliveryStatus.RETURNING},
    DeliveryStatus.RETURNING: {DeliveryStatus.RETURNED},
}
EXECUTION_TARGET_STATUSES = frozenset(
    status for status in _NEXT_EXECUTION_STATUS.values() if status is not None
)


class InvalidDeliveryTransition(ValueError):
    def __init__(self, current_status, new_status):
        self.current_status = current_status
        self.new_status = new_status
        super().__init__(f"Delivery cannot move from {current_status!r} to {new_status!r}.")


def next_execution_status(current_status):
    return _NEXT_EXECUTION_STATUS.get(current_status)


def validate_transition(current_status, new_status):
    """Validate one forward step in the assigned rider's execution workflow."""
    next_status = next_execution_status(current_status)
    if next_status is None or new_status != next_status:
        raise InvalidDeliveryTransition(current_status, new_status)


def validate_exception_transition(current_status, new_status):
    if new_status not in EXCEPTION_TRANSITIONS.get(current_status, ()):
        raise InvalidDeliveryTransition(current_status, new_status)


def can_cancel_delivery(status, *, picked_up_at, assigned_rider_id, assigned_at):
    if picked_up_at is not None:
        return False
    if status == DeliveryStatus.PLACED:
        return assigned_rider_id is None and assigned_at is None
    return status in (*PRE_PICKUP_STATUSES, DeliveryStatus.DELIVERY_EXCEPTION) and (
        assigned_rider_id is not None and assigned_at is not None
    )
