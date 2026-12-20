from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from accounts.services import start_session
from orders.services import create_order
from tracking.routing import GraphUnavailable, OutsideServiceArea, RouteNotFound


TEST_PASSWORD = "TrackPulse-Geo-Tests-427!"
COORDINATES = {
    "origin_latitude": "32.187700",
    "origin_longitude": "74.194500",
    "destination_latitude": "32.191000",
    "destination_longitude": "74.198000",
}
ROUTE = {
    "distance_km": 2.3,
    "estimated_duration_seconds": 420,
    "estimated_duration_minutes": 7.0,
    "route_geometry": {"type": "LineString", "coordinates": [[74.1945, 32.1877], [74.198, 32.191]]},
}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class GeospatialDispatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dispatcher = cls.create_user("geo_dispatcher", User.Role.DISPATCHER)
        cls.admin = cls.create_user("geo_admin", User.Role.ADMIN)
        cls.customer = cls.create_user("geo_customer", User.Role.CUSTOMER)
        cls.delivery_id = create_order(cls.customer, {
            "pickup_address": "Test pickup",
            "pickup_latitude": COORDINATES["origin_latitude"],
            "pickup_longitude": COORDINATES["origin_longitude"],
            "dropoff_address": "Test drop-off",
            "dropoff_latitude": COORDINATES["destination_latitude"],
            "dropoff_longitude": COORDINATES["destination_longitude"],
        }).delivery.pk

    @staticmethod
    def create_user(username, role):
        return User.objects.create_user(
            username=username, email=f"{username}@example.test", password=TEST_PASSWORD, role=role
        )

    def client_for(self, user):
        _, pair = start_session(user.email, TEST_PASSWORD, "Geospatial dispatch tests")
        return Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")

    def preview(self, client, payload=COORDINATES):
        csrf = client.get(reverse("accounts:csrf")).json()["csrf_token"]
        return client.post(
            reverse("dispatch:route-preview"),
            payload,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    def test_routes_require_dispatcher_role(self):
        candidates = reverse("dispatch:delivery-candidates", args=[self.delivery_id])
        anonymous = Client(enforce_csrf_checks=True)
        self.assertEqual(anonymous.get(candidates).status_code, 401)
        self.assertEqual(self.preview(anonymous).status_code, 401)
        for user in (self.admin, self.customer):
            with self.subTest(role=user.role):
                client = self.client_for(user)
                self.assertEqual(client.get(candidates).status_code, 403)
                self.assertEqual(self.preview(client).status_code, 403)

    @patch("tracking.route_views.RoutingService")
    def test_preview_returns_route_and_requires_csrf(self, service):
        client = self.client_for(self.dispatcher)
        incomplete = client.post(reverse("dispatch:route-preview"), COORDINATES, content_type="application/json")
        self.assertEqual(incomplete.status_code, 403)
        service.assert_not_called()

        service.return_value.route.return_value.as_dict.return_value = ROUTE
        response = self.preview(client)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), ROUTE)
        service.return_value.route.assert_called_once_with((32.1877, 74.1945), (32.191, 74.198))

    @patch("tracking.route_views.RoutingService")
    def test_preview_rejects_invalid_coordinates_before_routing(self, service):
        response = self.preview(self.client_for(self.dispatcher), {**COORDINATES, "origin_latitude": 91})
        self.assertEqual(response.status_code, 400)
        self.assertIn("origin_latitude", response.json()["error"]["fields"])
        service.assert_not_called()

    @patch("tracking.route_views.RoutingService")
    def test_preview_handles_routing_failures(self, service):
        client = self.client_for(self.dispatcher)
        for exception, status, code in (
            (OutsideServiceArea, 400, "outside_service_area"),
            (RouteNotFound, 422, "route_not_found"),
            (GraphUnavailable, 503, "road_graph_unavailable"),
        ):
            with self.subTest(code=code):
                service.return_value.route.side_effect = exception("Internal diagnostic")
                response = self.preview(client)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertNotIn(b"Internal diagnostic", response.content)

    @patch("dispatch.views.RiderRankingService")
    def test_candidates_use_delivery_pickup_and_report_empty_results(self, service):
        service.return_value.rank_for_pickup.return_value = {"search_radius_km": None, "candidates": []}
        client = self.client_for(self.dispatcher)
        response = client.get(reverse("dispatch:delivery-candidates", args=[self.delivery_id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "delivery_id": self.delivery_id, "search_radius_km": None, "candidates": [],
        })
        service.return_value.rank_for_pickup.assert_called_once_with((32.1877, 74.1945))

    @patch("dispatch.views.RiderRankingService")
    def test_unknown_delivery_returns_404_without_loading_graph(self, service):
        client = self.client_for(self.dispatcher)
        response = client.get(reverse("dispatch:delivery-candidates", args=[self.delivery_id + 1]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "resource_not_found")
        service.assert_not_called()

    @patch("dispatch.views.RiderRankingService")
    def test_candidates_handle_missing_graph_and_outside_pickup(self, service):
        client = self.client_for(self.dispatcher)
        url = reverse("dispatch:delivery-candidates", args=[self.delivery_id])
        for exception, status, code in (
            (GraphUnavailable, 503, "road_graph_unavailable"),
            (OutsideServiceArea, 400, "outside_service_area"),
        ):
            with self.subTest(code=code):
                service.return_value.rank_for_pickup.side_effect = exception("Internal diagnostic")
                response = client.get(url)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
