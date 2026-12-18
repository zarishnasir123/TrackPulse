from django.http import JsonResponse
from django.utils.timezone import now

from accounts.models import User
from accounts.permissions import require_roles
from core.api import api_methods, error_response, form_data, paginate
from dispatch.offer_lifecycle import OfferConflict, OfferNotFound, accept_offer, reject_offer
from dispatch.offer_selectors import rider_offers, serialize_offer

from .forms import AcceptDeliveryOfferForm, RejectDeliveryOfferForm


def _not_found():
    return error_response("resource_not_found", "Resource not found.", status=404)


@api_methods("GET")
@require_roles(User.Role.RIDER)
def list_offers(request):
    rider = getattr(request.user, "rider_profile", None)
    if rider is None:
        return _not_found()

    checked_at = now()
    offers = rider_offers(rider.pk, now=checked_at)
    return paginate(request, offers, lambda offer: serialize_offer(offer, now=checked_at))


@api_methods("GET")
@require_roles(User.Role.RIDER)
def offer_detail(request, offer_id=None):
    rider = getattr(request.user, "rider_profile", None)
    if rider is None:
        return _not_found()

    checked_at = now()
    offers = rider_offers(rider.pk, now=checked_at, active_only=offer_id is None)
    if offer_id is None:
        offer = offers.first()
    else:
        offer = offers.filter(pk=offer_id).first()
        if offer is None:
            return _not_found()

    return JsonResponse({"offer": None if offer is None else serialize_offer(offer, now=checked_at)})


@api_methods("POST")
@require_roles(User.Role.RIDER)
def accept_delivery_offer(request, offer_id):
    return _respond_to_offer(request, offer_id, AcceptDeliveryOfferForm, accept_offer, include_delivery=True)


@api_methods("POST")
@require_roles(User.Role.RIDER)
def reject_delivery_offer(request, offer_id):
    return _respond_to_offer(request, offer_id, RejectDeliveryOfferForm, reject_offer)


def _respond_to_offer(request, offer_id, form_class, decide, *, include_delivery=False):
    rider = getattr(request.user, "rider_profile", None)
    if rider is None:
        return _not_found()

    data, error = form_data(request, form_class, allow_empty=True)
    if error is not None:
        return error

    try:
        offer = decide(offer_id, rider_id=rider.pk, **data)
    except OfferNotFound:
        return _not_found()
    except OfferConflict as exc:
        return error_response(exc.code, "This offer can no longer be changed.", status=409)

    result = {"offer": serialize_offer(offer, now=now())}
    if include_delivery:
        delivery = offer.reservation.dispatch_job.delivery
        result["delivery"] = {
            "id": delivery.pk,
            "status": delivery.status,
            "assigned_rider_id": delivery.assigned_rider_id,
            "assigned_at": delivery.assigned_at,
        }
    return JsonResponse(result)
