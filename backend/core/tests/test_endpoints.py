import json
from unittest.mock import patch

from django.db import DatabaseError
from django.test import SimpleTestCase, TestCase
from django.urls import resolve, reverse

from orders.models import Delivery


class HealthDatabaseTests(TestCase):
    def test_health_reports_database_connected(self):
        response = self.client.get(reverse("core:health-check"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"service": "TrackPulse", "status": "healthy", "database": "connected"},
        )


class CoreEndpointTests(SimpleTestCase):
    def test_app_namespaces_disambiguate_shared_url_names(self):
        for name, url in (
            ("accounts:me", "/api/auth/me/"),
            ("tracking:me", "/api/riders/me/"),
            ("orders:orders", "/api/orders/"),
            ("dispatch:orders", "/api/dispatch/orders/"),
        ):
            with self.subTest(name=name):
                self.assertEqual(reverse(name), url)
                self.assertEqual(resolve(url).view_name, name)

    @patch("core.views.connection")
    def test_health_reports_database_unavailable(self, database):
        database.cursor.side_effect = DatabaseError("Synthetic connection error")

        response = self.client.get(reverse("core:health-check"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unhealthy", "database": "unavailable"})

    def test_health_rejects_non_get_requests(self):
        response = self.client.post(reverse("core:health-check"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.headers["Allow"], "GET")

    def test_swagger_page_links_to_openapi_schema(self):
        response = self.client.get(reverse("core:api-docs"))

        self.assertTemplateUsed(response, "core/api_docs.html")
        self.assertContains(response, f'data-schema-url="{reverse("core:openapi-schema")}"')
        self.assertContains(response, f'data-csrf-url="{reverse("accounts:csrf")}"')

    def openapi_schema(self):
        response = self.client.get(reverse("core:openapi-schema"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/json")
        try:
            schema = json.loads(b"".join(response.streaming_content))
        finally:
            response.close()
        return schema

    def test_openapi_schema_documents_bearer_auth_for_current_user(self):
        schema = self.openapi_schema()
        security = schema["paths"][reverse("accounts:me")]["get"]["security"]
        self.assertIn({"bearerAuth": []}, security)
        self.assertEqual(schema["components"]["securitySchemes"]["bearerAuth"]["scheme"], "bearer")

    def test_swagger_uses_all_delivery_statuses_in_responses_and_filters(self):
        components = self.openapi_schema()["components"]
        statuses = Delivery.Status.values
        self.assertEqual(components["schemas"]["DeliveryStatus"]["enum"], statuses)
        self.assertEqual(
            components["schemas"]["RiderDeliveryHistoryEvent"]["properties"]["previous_status"]["enum"],
            [*statuses, None],
        )
        self.assertEqual(
            components["schemas"]["DeliveryStatusEvent"]["properties"]["previous_status"]["enum"],
            [*statuses, None],
        )
        self.assertEqual(
            components["parameters"]["DispatchStatusFilter"]["schema"]["enum"],
            [*statuses, "ALL"],
        )

    def test_exception_workflow_schema_matches_routes_and_permissions(self):
        schema = self.openapi_schema()
        for name, parameter, method in (
            ("customer-deliveries:cancel", "delivery_id", "post"),
            ("rider-deliveries:report-exception", "delivery_id", "post"),
            ("rider-deliveries:start-return", "delivery_id", "post"),
            ("rider-deliveries:confirm-return", "delivery_id", "post"),
            ("dispatcher-exceptions:list", None, "get"),
            ("dispatcher-exceptions:resolve", "exception_id", "post"),
            ("live:delivery-ticket", "delivery_id", "post"),
            ("live:fleet-ticket", None, "post"),
        ):
            with self.subTest(name=name):
                url = reverse(name, kwargs={parameter: 123} if parameter else {}).replace("123", "{id}")
                operation = schema["paths"][url][method]
                expected = {"bearerAuth": [], "csrfToken": []} if method == "post" else {"bearerAuth": []}
                self.assertIn(expected, operation["security"])

    def test_swagger_dispatch_examples_share_a_pickup_and_rider_position(self):
        schema = self.openapi_schema()
        examples = schema["components"]["examples"]
        payloads = []
        for name in ("orders:orders", "tracking:location", "dispatch:route-preview"):
            operation = schema["paths"][reverse(name)]["post"]
            media = operation["requestBody"]["content"]["application/json"]
            reference = media["examples"]["demo"]["$ref"]
            payloads.append(examples[reference.rsplit("/", 1)[-1]]["value"])

        order, location, preview = payloads
        pickup = (order["pickup_latitude"], order["pickup_longitude"])
        rider = (location["latitude"], location["longitude"])
        self.assertEqual(pickup, (preview["destination_latitude"], preview["destination_longitude"]))
        self.assertEqual(rider, (preview["origin_latitude"], preview["origin_longitude"]))
        self.assertNotEqual(pickup, rider)
