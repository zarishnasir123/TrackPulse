import json
from unittest.mock import patch

from django.db import DatabaseError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


class HealthDatabaseTests(TestCase):
    def test_health_reports_database_connected(self):
        response = self.client.get(reverse("health-check"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"service": "TrackPulse", "status": "healthy", "database": "connected"},
        )


class CoreEndpointTests(SimpleTestCase):
    @patch("core.views.connection")
    def test_health_reports_database_unavailable(self, database):
        database.cursor.side_effect = DatabaseError("Synthetic connection error")

        response = self.client.get(reverse("health-check"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unhealthy", "database": "unavailable"})

    def test_health_rejects_non_get_requests(self):
        response = self.client.post(reverse("health-check"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.headers["Allow"], "GET")

    def test_swagger_page_links_to_openapi_schema(self):
        response = self.client.get(reverse("api-docs"))

        self.assertTemplateUsed(response, "core/api_docs.html")
        self.assertContains(response, f'data-schema-url="{reverse("openapi-schema")}"')

    def test_openapi_schema_documents_bearer_auth_for_current_user(self):
        response = self.client.get(reverse("openapi-schema"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/json")
        try:
            schema = json.loads(b"".join(response.streaming_content))
        finally:
            response.close()
        security = schema["paths"][reverse("auth-me")]["get"]["security"]
        self.assertIn({"bearerAuth": []}, security)
        self.assertEqual(schema["components"]["securitySchemes"]["bearerAuth"]["scheme"], "bearer")
