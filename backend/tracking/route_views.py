from django import forms
from django.http import JsonResponse

from accounts.permissions import require_auth
from core.api import api_methods, error_response, form_data

from .routing import GraphUnavailable, OutsideServiceArea, RouteNotFound, RoutingService


class RoutePreviewForm(forms.Form):
    origin_latitude = forms.DecimalField(min_value=-90, max_value=90, max_digits=9, decimal_places=6)
    origin_longitude = forms.DecimalField(min_value=-180, max_value=180, max_digits=9, decimal_places=6)
    destination_latitude = forms.DecimalField(min_value=-90, max_value=90, max_digits=9, decimal_places=6)
    destination_longitude = forms.DecimalField(min_value=-180, max_value=180, max_digits=9, decimal_places=6)


def geospatial_error(error):
    if isinstance(error, OutsideServiceArea):
        return error_response("outside_service_area", "Location is outside the supported service area.", status=400)
    if isinstance(error, RouteNotFound):
        return error_response("route_not_found", "A drivable route could not be found.", status=422)
    return error_response("road_graph_unavailable", "The prepared road network is unavailable.", status=503)


def route_response(request):
    data, error = form_data(request, RoutePreviewForm)
    if error is not None:
        return error

    origin = (float(data["origin_latitude"]), float(data["origin_longitude"]))
    destination = (float(data["destination_latitude"]), float(data["destination_longitude"]))
    try:
        route = RoutingService().route(origin, destination)
    except (OutsideServiceArea, RouteNotFound, GraphUnavailable) as exc:
        return geospatial_error(exc)
    return JsonResponse(route.as_dict())


@api_methods("POST")
@require_auth
def preview_route(request):
    """The fastest way between two points. It only describes public roads, so every role may ask."""
    return route_response(request)
