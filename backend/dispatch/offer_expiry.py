from itertools import chain

from django.utils import timezone

from .models import DeliveryOffer, RiderReservation
from .offer_lifecycle import expire_due_reservation


def process_expired_offers(*, batch_size=100):
    """Sweep overdue offers and orphaned reservations with separate row transactions."""
    now = timezone.now()
    due_offers = list(
        DeliveryOffer.objects.filter(status=DeliveryOffer.Status.PENDING, expires_at__lte=now)
        .order_by("expires_at", "id").values_list("reservation_id", flat=True)[:batch_size]
    )
    due_reservations = list(
        RiderReservation.objects.filter(status=RiderReservation.Status.ACTIVE, expires_at__lte=now)
        .order_by("expires_at", "id").values_list("pk", flat=True)[:batch_size]
    )
    reservation_ids = dict.fromkeys(chain(due_offers, due_reservations))
    return sum(expire_due_reservation(reservation_id) for reservation_id in reservation_ids)
