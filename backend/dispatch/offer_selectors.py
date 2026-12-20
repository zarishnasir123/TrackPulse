from math import ceil

from django.db.models import BooleanField, Case, Q, Value, When

from orders.models import Delivery

from .models import DeliveryOffer, DispatchJob, RiderReservation


def rider_offers(rider_id, *, now, active_only=False):
    offers = (
        DeliveryOffer.objects.filter(reservation__rider_id=rider_id)
        .select_related("reservation__dispatch_job__delivery__order")
        .order_by("-offered_at", "-pk")
    )
    actionable = Q(
        status=DeliveryOffer.Status.PENDING,
        expires_at__gt=now,
        reservation__status=RiderReservation.Status.ACTIVE,
        reservation__expires_at__gt=now,
        reservation__dispatch_job__status=DispatchJob.Status.WAITING_FOR_RESPONSE,
        reservation__dispatch_job__delivery__status=Delivery.Status.PLACED,
        reservation__dispatch_job__delivery__assigned_rider__isnull=True,
        reservation__dispatch_job__delivery__assigned_at__isnull=True,
    )
    if active_only:
        return offers.filter(actionable).annotate(is_actionable=Value(True))

    return offers.annotate(
        is_actionable=Case(When(actionable, then=Value(True)), default=Value(False), output_field=BooleanField())
    )


def serialize_offer(offer, *, now):
    delivery = offer.reservation.dispatch_job.delivery
    remaining_seconds = 0
    if offer.status == DeliveryOffer.Status.PENDING and offer.is_actionable:
        deadline = min(offer.expires_at, offer.reservation.expires_at)
        remaining_seconds = ceil((deadline - now).total_seconds())

    # Once the offer is gone, the addresses of somebody else's delivery are none of the rider's business.
    shows_places = remaining_seconds > 0 or offer.status == DeliveryOffer.Status.ACCEPTED
    return {
        "id": str(offer.pk),
        "delivery_id": delivery.pk,
        "order_id": delivery.order_id,
        "pickup": _place(delivery.order, "pickup") if shows_places else None,
        "dropoff": _place(delivery.order, "dropoff") if shows_places else None,
        "delivery_status": delivery.status,
        "status": offer.status,
        "pickup_distance_km": offer.pickup_distance_km,
        "estimated_duration_seconds": offer.estimated_duration_seconds,
        "offered_at": offer.offered_at,
        "expires_at": offer.expires_at,
        "remaining_seconds": remaining_seconds,
    }


def _place(order, name):
    return {
        "address": getattr(order, f"{name}_address"),
        "latitude": format(getattr(order, f"{name}_latitude"), ".6f"),
        "longitude": format(getattr(order, f"{name}_longitude"), ".6f"),
    }
