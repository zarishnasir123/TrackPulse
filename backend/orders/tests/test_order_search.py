from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from orders.models import Order
from orders.tests.test_delivery_integration import LIFECYCLE_SETTINGS, PICKUP, DeliveryScenario
from tracking.routing import RouteResult

DISPATCH = "/api/dispatch/orders/"


@override_settings(**LIFECYCLE_SETTINGS)
class OrderSearchTests(DeliveryScenario, TestCase):
    def ids(self, role, url):
        response = self.get(role, url)
        self.assertEqual(response.status_code, 200, response.content)
        return [order["id"] for order in response.json()["results"]]

    def test_customer_counts_and_groups_their_orders(self):
        open_order = self.place_delivery().order_id
        cancelled = self.place_delivery()
        self.assertEqual(self.cancel(cancelled).status_code, 200)
        self.place_delivery("other_customer")
        summary = self.get("customer", "/api/orders/summary/").json()
        self.assertEqual((summary["total"], summary["active"], summary["finished"]), (2, 1, 1))
        self.assertEqual((summary["by_status"]["PLACED"], summary["by_status"]["CANCELLED"]), (1, 1))
        self.assertEqual(self.ids("customer", "/api/orders/?group=active"), [open_order])
        self.assertEqual(self.ids("customer", "/api/orders/?group=finished"), [cancelled.order_id])
        self.assert_error(self.get("rider", "/api/orders/summary/"), 403)

    def test_search_finds_numbers_and_addresses(self):
        first, second = self.place_delivery().order, self.place_delivery().order
        Order.objects.filter(pk=first.pk).update(dropoff_address="Rose Garden 12")
        self.assertEqual(self.ids("customer", "/api/orders/?search=rose"), [first.pk])
        self.assertIn(second.pk, self.ids("customer", f"/api/orders/?search=%23{second.pk}"))
        self.assertEqual(self.ids("customer", "/api/orders/?search=99999999999999999999999"), [])

    def test_dispatcher_filters_and_sorts_on_the_server(self):
        mine, theirs = self.place_delivery().order, self.place_delivery("other_customer").order
        Order.objects.filter(pk=mine.pk).update(created_at=timezone.now() - timedelta(days=3))
        today, old = timezone.localdate(), timezone.localdate() - timedelta(days=3)
        for query, expected in (
            ("status=ALL", [theirs.pk, mine.pk]),
            ("status=ALL&ordering=created_at", [mine.pk, theirs.pk]),
            ("status=ALL&ordering=customer", [mine.pk, theirs.pk]),
            ("group=active&ordering=-customer", [theirs.pk, mine.pk]),
            (f"status=ALL&created_from={today}", [theirs.pk]),
            (f"status=ALL&created_from={old}&created_to={old}", [mine.pk]),
            (f"status=ALL&customer_id={self.customer.pk}", [mine.pk]),
            (f"status=ALL&rider_id={self.rider.pk}", []),
            ("group=finished", []),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.ids("dispatcher", f"{DISPATCH}?{query}"), expected)
        self.assert_error(self.get("dispatcher", f"{DISPATCH}?ordering=password"), 400)

    def test_dispatcher_opens_an_order_with_its_history_and_jobs(self):
        delivery, _ = self.assigned_delivery()
        data = self.get("dispatcher", f"{DISPATCH}{delivery.order_id}/").json()
        self.assertEqual(data["order"]["customer_name"], self.customer.username)
        self.assertEqual(data["order"]["delivery"]["assigned_rider"]["name"], self.rider.user.username)
        self.assertEqual([s["new_status"] for s in data["order"]["delivery"]["status_history"]], ["PLACED", "ASSIGNED"])
        self.assertEqual(data["dispatch_job_ids"], [delivery.dispatch_jobs.get().pk])
        self.assert_error(self.get("dispatcher", f"{DISPATCH}999999/"), 404)
        self.assert_error(self.get("customer", f"{DISPATCH}{delivery.order_id}/"), 403)

        job = self.get("dispatcher", f"/api/dispatch/jobs/{data['dispatch_job_ids'][0]}/").json()
        self.assertEqual(job["job"]["order_id"], delivery.order_id)
        self.assertEqual([(o["status"], o["rider_name"]) for o in job["offers"]], [("ACCEPTED", self.rider.user.username)])
        self.assertNotIn("claim_token", job["job"])

    def test_activity_lists_the_newest_changes_first(self):
        delivery, _ = self.assigned_delivery()
        changes = self.get("dispatcher", "/api/dispatch/activity/").json()["results"]
        self.assertEqual([(c["order_id"], c["new_status"], c["source"]) for c in changes], [
            (delivery.order_id, "ASSIGNED", "RIDER"), (delivery.order_id, "PLACED", "CUSTOMER"),
        ])
        self.assert_error(self.get("rider", "/api/dispatch/activity/"), 403)

    def test_rider_list_shows_names_and_current_deliveries(self):
        delivery, _ = self.assigned_delivery()
        riders = {r["name"]: r for r in self.get("dispatcher", "/api/dispatch/riders/").json()["results"]}
        self.assertEqual(riders[self.rider.user.username]["current_delivery"], {
            "id": delivery.pk, "order_id": delivery.order_id, "status": "ASSIGNED",
        })
        self.assertIsNone(riders[self.other_rider.user.username]["current_delivery"])
        found = self.get("dispatcher", "/api/dispatch/riders/?search=other_rider").json()["results"]
        self.assertEqual([r["id"] for r in found], [self.other_rider.pk])

    def test_every_signed_in_role_may_ask_for_a_road_route(self):
        body = {
            "origin_latitude": PICKUP[0], "origin_longitude": PICKUP[1],
            "destination_latitude": "32.191000", "destination_longitude": "74.198000",
        }
        route = RouteResult(distance_m=1234, duration_seconds=90, coordinates=((74.1945, 32.1877), (74.198, 32.191)))
        with patch("tracking.route_views.RoutingService") as service:
            service.return_value.route.return_value = route
            for role in ("customer", "rider", "dispatcher"):
                response = self.post(role, "/api/routes/preview/", body)
                self.assertEqual((response.status_code, response.json()["distance_km"]), (200, 1.234))
        self.assert_error(self.client.post("/api/routes/preview/"), 401)
