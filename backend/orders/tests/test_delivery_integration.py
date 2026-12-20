from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from threading import Event
from time import monotonic
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.tests.test_jwt import PASSWORD, get_api, new_client, post_json
from core.test_runner import kafka_down, redis_down
from dispatch.engine import DispatchEngine
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation
from dispatch.reservation_service import ReservationConflict, reserve_rider
from dispatch.rider_search import RiderRankingService
from dispatch.services import set_job_state
from events.models import OutboxEvent
from orders.models import (
    Delivery, DeliveryAssignmentHistory, DeliveryException, DeliveryStatusHistory, DeliveryVerification, Order,
)
from orders.tests.test_delivery_verification_api import POD_TEST_SETTINGS, sign_in
from tracking.routing import RouteResult


LIFECYCLE_SETTINGS = {
    **POD_TEST_SETTINGS,
    "TRACKPULSE_ENABLE_DISPATCH_OFFERS": True,
    "TRACKPULSE_DISPATCH_LEASE_SECONDS": 120,
    "TRACKPULSE_DISPATCH_DEADLINE_SECONDS": 180,
    "TRACKPULSE_GPS_FRESHNESS_SECONDS": 120,
    "TRACKPULSE_RIDER_RESERVATION_SECONDS": 120,
}
PICKUP = ("32.187700", "74.194500")
DROPOFF = ("32.191000", "74.198000")
ORDER_PAYLOAD = {
    "pickup_address": "Ground Floor Help Desk",
    "pickup_latitude": PICKUP[0],
    "pickup_longitude": PICKUP[1],
    "dropoff_address": "Reception Desk",
    "dropoff_latitude": DROPOFF[0],
    "dropoff_longitude": DROPOFF[1],
}
EXCEPTION_LIST_URL = "/api/dispatcher/delivery-exceptions/"
LOCATION_URL = "/api/riders/me/location/"


class DeliveryScenario:
    def setUp(self):
        super().setUp()
        roles = {
            "customer": User.Role.CUSTOMER, "other_customer": User.Role.CUSTOMER,
            "rider": User.Role.RIDER, "other_rider": User.Role.RIDER, "dispatcher": User.Role.DISPATCHER,
        }
        self.sessions = {}
        for name, role in roles.items():
            user = User.objects.create_user(
                username=f"lifecycle-{name}", email=f"lifecycle-{name}@example.test", role=role,
                password=PASSWORD,
            )
            client = new_client()
            self.sessions[name] = (client, sign_in(client, user))
            if role == User.Role.RIDER:
                self.assertEqual(self.post(name, "/api/riders/me/go-online/").status_code, 200)
                setattr(self, name, RiderProfile.objects.get(user=user))
            else:
                setattr(self, name, user)

        router = Mock()
        router.route.return_value = RouteResult(distance_m=1000, duration_seconds=100)
        self.engine = DispatchEngine(RiderRankingService(router=router))

    def post(self, role, url, data=None, *, separate_client=False):
        client, token = self.sessions[role]
        return post_json(new_client() if separate_client else client, url, {} if data is None else data, token)

    def get(self, role, url):
        client, token = self.sessions[role]
        return get_api(client, url, token)

    @staticmethod
    def rider_url(delivery, action):
        return f"/api/rider/deliveries/{delivery.pk}/{action}/"

    @staticmethod
    def customer_url(delivery, action):
        return f"/api/customer/deliveries/{delivery.pk}/{action}/"

    @staticmethod
    def offer_url(offer):
        return f"/api/riders/offers/{offer.pk}/accept/"

    def assert_error(self, response, status, code=None):
        self.assertEqual(response.status_code, status)
        if code:
            self.assertEqual(response.json()["error"]["code"], code)

    def place_delivery(self, customer="customer"):
        response = self.post(customer, "/api/orders/", ORDER_PAYLOAD)
        self.assertEqual(response.status_code, 201)
        return Order.objects.get(pk=response.json()["order"]["id"]).delivery

    @staticmethod
    def reading(position=PICKUP, *, timestamp=None, accuracy=12):
        return {
            "latitude": position[0], "longitude": position[1],
            "recorded_at": (timestamp if timestamp is not None else timezone.now()).isoformat(),
            "accuracy_meters": accuracy,
        }

    def gps(self, rider="rider", position=PICKUP, *, accuracy=12):
        response = self.post(rider, LOCATION_URL, self.reading(position, accuracy=accuracy))
        self.assertEqual(response.status_code, 202)
        return response

    def offer_next(self, delivery, rider="rider"):
        self.gps(rider)
        self.assertTrue(self.engine.process_next())
        rider_id = getattr(self, rider).pk
        offer = DeliveryOffer.objects.get(
            reservation__dispatch_job__delivery_id=delivery.pk, status=DeliveryOffer.Status.PENDING,
        )
        self.assertEqual(offer.reservation.rider_id, rider_id)
        self.assertEqual(offer.reservation.status, RiderReservation.Status.ACTIVE)
        return offer

    def assigned_delivery(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        response = self.post("rider", self.offer_url(offer))
        self.assertEqual(response.status_code, 200)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.Status.ASSIGNED)
        return delivery, offer

    def action(self, delivery, name, target, *, data=None, rider="rider"):
        response = self.post(rider, self.rider_url(delivery, name), data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["delivery"]["status"], target)
        return response

    def at_pickup(self, delivery):
        self.action(delivery, "start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.gps()
        self.action(delivery, "arrive-pickup", Delivery.Status.ARRIVED_AT_PICKUP)

    def at_dropoff(self, delivery):
        self.at_pickup(delivery)
        self.action(delivery, "confirm-pickup", Delivery.Status.PICKED_UP)
        self.action(delivery, "start-transit", Delivery.Status.IN_TRANSIT)
        self.gps(position=DROPOFF)
        self.action(delivery, "arrive-dropoff", Delivery.Status.ARRIVED_AT_DROPOFF)

    def generate_code(self, delivery):
        response = self.post("customer", self.customer_url(delivery, "verification/generate"))
        self.assertEqual(response.status_code, 201)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()["verification"]

    def cancel(self, delivery, customer="customer"):
        return self.post(customer, self.customer_url(delivery, "cancel"), {"reason": "Synthetic cancellation"})

    def report(self, delivery, reason, rider="rider"):
        return self.post(rider, self.rider_url(delivery, "report-exception"), {
            "reason_code": reason, "description": "Synthetic delivery issue",
        })

    def resolve(self, exception_id, action, role="dispatcher"):
        return self.post(role, f"/api/dispatcher/exceptions/{exception_id}/resolve/", {
            "action": action, "reason": "Synthetic resolution review",
        })

    def assert_current_state(self, delivery, status, rider_availability):
        delivery.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(delivery.status, status)
        self.assertEqual(self.rider.availability_status, rider_availability)


@override_settings(**LIFECYCLE_SETTINGS)
class DeliveryLifecycleEndToEndTests(DeliveryScenario, TestCase):
    def test_order_through_worker_offer_gps_and_otp_releases_rider_for_second_customer(self):
        delivery, offer = self.assigned_delivery()
        with self.subTest("skipped transition"):
            self.assert_error(
                self.post("rider", self.rider_url(delivery, "confirm-pickup")),
                409, "invalid_delivery_transition",
            )
        self.action(delivery, "start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
        arrive_url = self.rider_url(delivery, "arrive-pickup")
        stale = self.reading(timestamp=timezone.now() - timedelta(seconds=31))
        self.assert_error(self.post("rider", arrive_url, stale), 409, "gps_location_stale")
        for position, accuracy, error in (
            (PICKUP, 65, "gps_accuracy_insufficient"),
            (DROPOFF, 12, "outside_pickup_geofence"),
        ):
            with self.subTest(error=error):
                self.gps(position=position, accuracy=accuracy)
                self.assert_error(self.post("rider", arrive_url), 409, error)
                self.assert_current_state(delivery, Delivery.Status.EN_ROUTE_TO_PICKUP, "BUSY")
        self.gps()
        response = self.action(delivery, "arrive-pickup", Delivery.Status.ARRIVED_AT_PICKUP)
        self.assertEqual(response.json()["distance_meters"], 0)
        self.action(delivery, "confirm-pickup", Delivery.Status.PICKED_UP)
        self.assert_error(
            self.post("rider", self.rider_url(delivery, "start-pickup")),
            409, "invalid_delivery_transition",
        )
        self.action(delivery, "start-transit", Delivery.Status.IN_TRANSIT)
        self.gps(position=DROPOFF)
        self.action(delivery, "arrive-dropoff", Delivery.Status.ARRIVED_AT_DROPOFF)
        verification = self.generate_code(delivery)
        wrong = "000000" if verification["otp"] != "000000" else "000001"
        self.assert_error(
            self.post("rider", self.rider_url(delivery, "complete"), {"otp": wrong}), 409, "invalid_otp",
        )
        self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).failed_attempts, 1)
        self.action(delivery, "complete", Delivery.Status.DELIVERED, data={"otp": verification["otp"]})
        self.assert_current_state(delivery, Delivery.Status.DELIVERED, "AVAILABLE")
        self.assertEqual(
            list(delivery.status_history.values_list("new_status", flat=True)),
            [
                "PLACED", "ASSIGNED", "EN_ROUTE_TO_PICKUP", "ARRIVED_AT_PICKUP",
                "PICKED_UP", "IN_TRANSIT", "ARRIVED_AT_DROPOFF", "DELIVERED",
            ],
        )
        self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).status, "VERIFIED")
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.ACCEPTED)
        other_delivery = self.place_delivery("other_customer")
        self.assertEqual(self.offer_next(other_delivery).reservation.rider_id, self.rider.pk)

    def test_kafka_and_redis_outage_stops_live_tracking_but_not_the_delivery(self):
        delivery, _ = self.assigned_delivery()
        with kafka_down(), redis_down():
            self.assert_error(self.post("rider", LOCATION_URL, self.reading()), 503, "location_not_accepted")
            self.action(delivery, "start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
            self.action(delivery, "arrive-pickup", Delivery.Status.ARRIVED_AT_PICKUP, data=self.reading())
            self.action(delivery, "confirm-pickup", Delivery.Status.PICKED_UP)
            self.action(delivery, "start-transit", Delivery.Status.IN_TRANSIT)
            at_dropoff = self.reading(DROPOFF)
            self.action(delivery, "arrive-dropoff", Delivery.Status.ARRIVED_AT_DROPOFF, data=at_dropoff)
            code = {"otp": self.generate_code(delivery)["otp"]}
            self.action(delivery, "complete", Delivery.Status.DELIVERED, data={**code, **at_dropoff})
        # The event is safe in the outbox until Kafka is back.
        self.assertEqual(OutboxEvent.objects.get(event_type="delivery.delivered").status, "PENDING")
        arrival = delivery.status_history.get(new_status=Delivery.Status.ARRIVED_AT_DROPOFF)
        self.assertEqual((arrival.metadata["distance_meters"], arrival.metadata["accuracy_meters"]), (0, 12))

    def test_cancellation_during_search_invalidates_claim_and_blocks_stale_result(self):
        delivery = self.place_delivery()
        self.gps()
        claim = self.engine.scheduler.claim_next()
        self.assertIsNotNone(claim)
        self.assertEqual(claim.delivery_id, delivery.pk)
        self.assertIsNotNone(claim.token)
        self.assertEqual(self.cancel(delivery).status_code, 200)
        self.assertEqual(self.cancel(delivery).status_code, 200)
        self.assertFalse(self.engine.process_claim(claim))
        self.assertFalse(self.engine.process_next())
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        job = DispatchJob.objects.get(pk=claim.job_id)
        self.assertEqual(job.status, DispatchJob.Status.CANCELLED)
        self.assertIsNone(job.claim_token)
        self.assertIsNone(job.lease_expires_at)
        self.assertEqual(job.attempts.get(pk=claim.attempt_id).outcome, DispatchAttempt.Outcome.CANCELLED)
        self.assertFalse(job.reservations.exists())
        cancellation = delivery.status_history.get(new_status=Delivery.Status.CANCELLED)
        self.assertEqual(cancellation.actor_id, self.customer.pk)
        self.assertEqual(cancellation.source, DeliveryStatusHistory.Source.CUSTOMER)

    def test_cancellation_of_pending_offer_releases_hold_and_blocks_assignment(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        self.assertEqual(self.cancel(delivery).status_code, 200)
        self.assert_error(self.post("rider", self.offer_url(offer)), 409)
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.CANCELLED)
        self.assertEqual(offer.reservation.status, RiderReservation.Status.RELEASED)
        self.assertEqual(offer.reservation.dispatch_job.status, DispatchJob.Status.CANCELLED)
        self.assertIsNone(delivery.assigned_rider_id)

    def test_pre_pickup_cancellation_preserves_settled_dispatch(self):
        delivery, offer = self.assigned_delivery()
        self.at_pickup(delivery)
        self.assertEqual(self.cancel(delivery).status_code, 200)
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        self.assertIsNone(delivery.picked_up_at)
        self.assertIsNotNone(delivery.cancelled_at)
        self.assertEqual(delivery.status_history.get(new_status="CANCELLED").previous_status, "ARRIVED_AT_PICKUP")
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.ACCEPTED)
        self.assertEqual(offer.reservation.status, RiderReservation.Status.CONSUMED)
        self.assertEqual(offer.reservation.dispatch_job.status, DispatchJob.Status.ASSIGNED)
        assignment = DeliveryAssignmentHistory.objects.get(delivery=delivery, rider=self.rider)
        self.assertEqual(assignment.end_reason, "CANCELLED")
        self.assertEqual(assignment.ended_at, delivery.cancelled_at)
        self.assertFalse(self.engine.process_next())

    def test_cancellation_rolls_back_released_hold_when_audit_write_fails(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        with patch.object(DeliveryStatusHistory, "save", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaisesMessage(RuntimeError, "Synthetic audit failure"):
                self.cancel(delivery)
        self.assert_current_state(delivery, Delivery.Status.PLACED, "RESERVED")
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.PENDING)
        self.assertEqual(offer.reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(offer.reservation.dispatch_job.status, DispatchJob.Status.WAITING_FOR_RESPONSE)
        self.assertEqual(delivery.status_history.count(), 1)

    def test_exception_actions_require_role_ownership_and_csrf(self):
        delivery, _ = self.assigned_delivery()
        self.assert_error(self.cancel(delivery, "other_customer"), 404)
        self.assert_error(self.cancel(delivery, "rider"), 403)
        self.assert_error(self.report(delivery, "RIDER_BREAKDOWN", "other_rider"), 404)
        self.assert_error(self.report(delivery, "RIDER_BREAKDOWN", "customer"), 403)
        self.assert_error(self.report(delivery, "UNKNOWN_REASON"), 400)
        self.assert_error(self.post("rider", self.rider_url(delivery, "start-return")), 409)
        self.assert_error(self.post(
            "rider", self.rider_url(delivery, "confirm-return"), {"handover_confirmed": True},
        ), 409)
        self.assert_error(self.post("rider", self.rider_url(delivery, "report-exception"), {
            "reason_code": "RIDER_BREAKDOWN", "description": "x" * 501,
        }), 400)
        self.assert_error(self.get("rider", EXCEPTION_LIST_URL), 403)
        self.assert_error(self.get("customer", EXCEPTION_LIST_URL), 403)
        client, token = self.sessions["rider"]
        self.assert_error(client.post(
            self.rider_url(delivery, "report-exception"),
            {"reason_code": "RIDER_BREAKDOWN"}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        ), 403, "csrf_failed")
        self.assert_current_state(delivery, Delivery.Status.ASSIGNED, "BUSY")

    def test_breakdown_redispatch_preserves_first_assignment_and_assigns_second_rider(self):
        delivery, first_offer = self.assigned_delivery()
        self.action(delivery, "start-pickup", Delivery.Status.EN_ROUTE_TO_PICKUP)
        report = self.report(delivery, "RIDER_BREAKDOWN")
        self.assertEqual(report.status_code, 201)
        exception_id = report.json()["exception"]["id"]
        repeated_report = self.report(delivery, "RIDER_BREAKDOWN")
        self.assertEqual(repeated_report.status_code, 201)
        self.assertEqual(repeated_report.json()["exception"]["id"], exception_id)
        listed = self.get("dispatcher", EXCEPTION_LIST_URL).json()["results"][0]
        self.assertEqual((listed["id"], listed["order_id"]), (exception_id, delivery.order_id))
        self.assertEqual(listed["reported_by_name"], self.rider.user.username)
        self.assert_error(self.resolve(exception_id, "REDISPATCH", role="rider"), 403)
        self.assertEqual(self.resolve(exception_id, "REDISPATCH").status_code, 200)
        self.assertEqual(self.resolve(exception_id, "REDISPATCH").status_code, 200)
        self.assert_error(self.resolve(exception_id, "RESUME"), 409, "delivery_exception_resolved")
        self.assertEqual(delivery.exceptions.count(), 1)
        self.assertEqual(delivery.status_history.filter(new_status="DELIVERY_EXCEPTION").count(), 1)
        delivery.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.Status.PLACED)
        self.assertIsNone(delivery.assigned_rider_id)
        self.assertFalse(self.rider.is_online)
        first_offer.refresh_from_db()
        first_job = first_offer.reservation.dispatch_job
        self.assertEqual(first_offer.status, DeliveryOffer.Status.ACCEPTED)
        self.assertEqual(first_offer.reservation.status, RiderReservation.Status.CONSUMED)
        self.assertEqual(first_job.status, DispatchJob.Status.ASSIGNED)
        old_assignment = DeliveryAssignmentHistory.objects.get(delivery=delivery, rider=self.rider)
        self.assertEqual(old_assignment.dispatch_job_id, first_job.pk)
        self.assertEqual(old_assignment.end_reason, "REASSIGNED")
        self.assertIsNotNone(old_assignment.ended_at)
        jobs = DispatchJob.objects.filter(delivery=delivery)
        self.assertEqual(jobs.count(), 2)
        self.assertEqual(jobs.filter(status=DispatchJob.Status.PENDING).count(), 1)
        # Even if repaired and online again, the released rider is excluded from this delivery.
        self.assertEqual(self.post("rider", "/api/riders/me/go-online/").status_code, 200)
        self.gps()

        next_offer = self.offer_next(delivery, "other_rider")
        self.assertEqual(self.post("other_rider", self.offer_url(next_offer)).status_code, 200)
        delivery.refresh_from_db()
        self.assertEqual(delivery.assigned_rider_id, self.other_rider.pk)
        self.assertEqual(delivery.status, Delivery.Status.ASSIGNED)
        new_assignment = DeliveryAssignmentHistory.objects.get(delivery=delivery, rider=self.other_rider)
        self.assertIsNone(new_assignment.ended_at)
        self.assertGreaterEqual(new_assignment.assigned_at, old_assignment.ended_at)
        self.assertEqual(new_assignment.dispatch_job_id, next_offer.reservation.dispatch_job_id)
        self.assertNotEqual(new_assignment.dispatch_job_id, first_job.pk)
        old_job_api = self.get("dispatcher", f"/api/dispatch/jobs/{first_job.pk}/")
        self.assertEqual(old_job_api.status_code, 200)
        self.assertEqual(old_job_api.json()["job"]["selected_rider_id"], self.rider.pk)
        self.assertEqual(old_job_api.json()["job"]["selected_rider"]["name"], self.rider.user.username)
        self.assertEqual(old_job_api.json()["latest_offer"]["status"], "ACCEPTED")
        self.assertEqual(list(delivery.status_history.filter(new_status="ASSIGNED").values_list(
            "actor_id", flat=True,
        )), [self.rider.user_id, self.other_rider.user_id])
        self.assert_error(self.post("rider", self.rider_url(delivery, "start-pickup")), 404)

    def test_redispatch_rolls_back_exception_resolution_and_assignment_end_if_audit_fails(self):
        delivery, offer = self.assigned_delivery()
        report = self.report(delivery, "RIDER_BREAKDOWN")
        self.assertEqual(report.status_code, 201)
        exception_id = report.json()["exception"]["id"]

        with patch.object(DeliveryStatusHistory, "save", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaisesMessage(RuntimeError, "Synthetic audit failure"):
                self.resolve(exception_id, "REDISPATCH")

        self.assert_current_state(delivery, Delivery.Status.DELIVERY_EXCEPTION, "BUSY")
        self.assertEqual(delivery.assigned_rider_id, self.rider.pk)
        exception = DeliveryException.objects.get(pk=exception_id)
        self.assertEqual(exception.resolution_status, "OPEN")
        self.assertIsNone(exception.resolved_at)
        self.assertIsNone(delivery.assignment_history.get().ended_at)
        self.assertEqual(list(delivery.dispatch_jobs.values_list("pk", flat=True)), [offer.reservation.dispatch_job_id])

    def test_post_pickup_exception_revokes_otp_and_holds_capacity_until_verified_return(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        verification = self.generate_code(delivery)
        self.assert_error(self.cancel(delivery), 409)
        report = self.report(delivery, "CUSTOMER_UNAVAILABLE")
        self.assertEqual(report.status_code, 201)
        exception_id = report.json()["exception"]["id"]
        self.assert_current_state(delivery, Delivery.Status.DELIVERY_EXCEPTION, "BUSY")
        self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).status, "REVOKED")
        self.assert_error(self.resolve(exception_id, "REDISPATCH"), 409)
        self.assertEqual(self.resolve(exception_id, "RETURN").status_code, 200)
        self.assertEqual(self.get("dispatcher", EXCEPTION_LIST_URL).json()["results"], [])
        resolved = self.get("dispatcher", f"{EXCEPTION_LIST_URL}?status=RESOLVED").json()["results"]
        self.assertEqual([item["id"] for item in resolved], [exception_id])
        self.assertEqual(resolved[0]["resolution_action"], "RETURN")
        self.assert_current_state(delivery, Delivery.Status.RETURN_REQUIRED, "BUSY")
        self.action(delivery, "start-return", Delivery.Status.RETURNING)
        confirm_url = self.rider_url(delivery, "confirm-return")
        for invalid in (False, "true", 1):
            self.assert_error(self.post("rider", confirm_url, {"handover_confirmed": invalid}), 400)
        self.assert_error(self.post("rider", confirm_url, {"handover_confirmed": True}), 409, "outside_pickup_geofence")
        self.assert_error(self.post("other_rider", confirm_url, {"handover_confirmed": True}), 404)
        self.assert_current_state(delivery, Delivery.Status.RETURNING, "BUSY")
        handover = {"handover_confirmed": True, **self.reading(PICKUP)}
        self.action(delivery, "confirm-return", Delivery.Status.RETURNED, data=handover)
        self.action(delivery, "confirm-return", Delivery.Status.RETURNED, data={"handover_confirmed": True})
        self.assert_current_state(delivery, Delivery.Status.RETURNED, "AVAILABLE")
        assignment = DeliveryAssignmentHistory.objects.get(delivery=delivery, rider=self.rider)
        self.assertEqual(assignment.end_reason, "RETURNED")
        self.assertEqual(assignment.ended_at, delivery.returned_at)
        self.assertFalse(self.engine.process_next())
        self.assertIsNone(delivery.delivered_at)
        returned = delivery.status_history.get(new_status=Delivery.Status.RETURNED)
        self.assertEqual(returned.actor_id, self.rider.user_id)
        self.assertEqual(returned.metadata["distance_meters"], 0)
        self.assertIsNotNone(returned.latitude)
        self.assertIsNotNone(returned.longitude)
        self.assertEqual(
            list(delivery.status_history.order_by("-id").values_list("new_status", flat=True)[:4]),
            ["RETURNED", "RETURNING", "RETURN_REQUIRED", "DELIVERY_EXCEPTION"],
        )

    def test_dispatcher_can_resume_post_pickup_exception_and_new_otp_completes_delivery(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        original_code = self.generate_code(delivery)
        report = self.report(delivery, "CUSTOMER_UNAVAILABLE")
        self.assertEqual(report.status_code, 201)
        resolution = self.resolve(report.json()["exception"]["id"], "RESUME")
        self.assertEqual(resolution.status_code, 200)
        self.assert_current_state(delivery, Delivery.Status.IN_TRANSIT, "BUSY")
        self.gps(position=DROPOFF)
        self.action(delivery, "arrive-dropoff", Delivery.Status.ARRIVED_AT_DROPOFF)
        issued = self.generate_code(delivery)
        self.assertNotEqual(original_code["otp"], issued["otp"])
        self.action(delivery, "complete", Delivery.Status.DELIVERED, data={"otp": issued["otp"]})
        self.assert_current_state(delivery, Delivery.Status.DELIVERED, "AVAILABLE")

    def test_five_wrong_codes_leave_delivery_at_dropoff_and_rider_busy(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        verification = self.generate_code(delivery)
        wrong = "000000" if verification["otp"] != "000000" else "000001"
        for attempt in range(1, 6):
            with self.subTest(attempt=attempt):
                response = self.post("rider", self.rider_url(delivery, "complete"), {"otp": wrong})
                self.assert_error(
                    response, 409 if attempt < 5 else 429,
                    "invalid_otp" if attempt < 5 else "verification_attempt_limit",
                )
                self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).failed_attempts, attempt)
        self.assert_current_state(delivery, Delivery.Status.ARRIVED_AT_DROPOFF, "BUSY")
        self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).status, "LOCKED")
        self.assertFalse(delivery.status_history.filter(new_status=Delivery.Status.DELIVERED).exists())

@skipUnless(connection.vendor == "postgresql", "Delivery lifecycle races use PostgreSQL row locks.")
@override_settings(**LIFECYCLE_SETTINGS)
class DeliveryLifecycleConcurrencyTests(DeliveryScenario, TransactionTestCase):
    def run_while_first_holds_transaction(self, first_call, second_call, *, during=None):
        first_ready = Queue()
        second_ready = Queue()
        release_first = Event()

        def execute(call, ready, *, hold=False):
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '12s'")
                    cursor.execute("SET statement_timeout = '15s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]

                if not hold:
                    ready.put(pid)
                    return call()

                with transaction.atomic():
                    result = call()
                    ready.put(pid)
                    if not release_first.wait(12):
                        raise TimeoutError("The first transaction was not released.")
                return result
            except Exception as exc:
                ready.put(exc)
                raise
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(execute, first_call, first_ready, hold=True)
            try:
                first_pid = first_ready.get(timeout=8)
                if isinstance(first_pid, Exception):
                    raise first_pid
                second = executor.submit(execute, second_call, second_ready)
                second_pid = second_ready.get(timeout=8)
                if isinstance(second_pid, Exception):
                    raise second_pid
                self.assertNotEqual(first_pid, second_pid)
                self.assert_second_connection_blocked(second, first_pid, second_pid)
                if during is not None:
                    during()
            finally:
                release_first.set()
            return first.result(timeout=8), second.result(timeout=8)

    def assert_second_connection_blocked(self, second, first_pid, second_pid):
        deadline = monotonic() + 5
        poll_pause = Event()
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT %s = ANY(pg_blocking_pids(%s))", (first_pid, second_pid))
                if cursor.fetchone()[0]:
                    return
            if second.done():
                second.result()
                self.fail("The second operation completed without waiting for the first transaction.")
            poll_pause.wait(0.025)
        self.fail("PostgreSQL did not report the expected lock contention.")

    def separate_post(self, role, url, data=None):
        return lambda: self.post(role, url, data, separate_client=True)

    def test_cancellation_wins_offer_acceptance_race(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        first, second = self.run_while_first_holds_transaction(
            self.separate_post("customer", self.customer_url(delivery, "cancel")),
            self.separate_post("rider", self.offer_url(offer)),
        )
        self.assertEqual(first.status_code, 200)
        self.assert_error(second, 409)
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        self.assertIsNone(delivery.assigned_rider_id)
        self.assertEqual(list(delivery.status_history.values_list("new_status", flat=True)), ["PLACED", "CANCELLED"])
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.CANCELLED)

    def test_acceptance_wins_but_pre_pickup_cancellation_preserves_its_history(self):
        delivery = self.place_delivery()
        offer = self.offer_next(delivery)
        first, second = self.run_while_first_holds_transaction(
            self.separate_post("rider", self.offer_url(offer)),
            self.separate_post("customer", self.customer_url(delivery, "cancel")),
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        self.assertEqual(
            list(delivery.status_history.values_list("new_status", flat=True)),
            ["PLACED", "ASSIGNED", "CANCELLED"],
        )
        offer.refresh_from_db()
        self.assertEqual(offer.status, DeliveryOffer.Status.ACCEPTED)
        self.assertEqual(offer.reservation.status, RiderReservation.Status.CONSUMED)
        self.assertEqual(offer.reservation.dispatch_job.status, DispatchJob.Status.ASSIGNED)

    def test_cancellation_wins_pickup_confirmation_race(self):
        delivery, _ = self.assigned_delivery()
        self.at_pickup(delivery)
        first, second = self.run_while_first_holds_transaction(
            self.separate_post("customer", self.customer_url(delivery, "cancel")),
            self.separate_post("rider", self.rider_url(delivery, "confirm-pickup")),
        )
        self.assertEqual(first.status_code, 200)
        self.assertIn(second.status_code, (404, 409))
        self.assert_current_state(delivery, Delivery.Status.CANCELLED, "AVAILABLE")
        self.assertIsNone(delivery.picked_up_at)
        self.assertFalse(delivery.status_history.filter(new_status="PICKED_UP").exists())

    def test_pickup_confirmation_wins_and_customer_cannot_cancel_custody(self):
        delivery, _ = self.assigned_delivery()
        self.at_pickup(delivery)
        first, second = self.run_while_first_holds_transaction(
            self.separate_post("rider", self.rider_url(delivery, "confirm-pickup")),
            self.separate_post("customer", self.customer_url(delivery, "cancel")),
        )
        self.assertEqual(first.status_code, 200)
        self.assert_error(second, 409)
        self.assert_current_state(delivery, Delivery.Status.PICKED_UP, "BUSY")
        self.assertIsNotNone(delivery.picked_up_at)
        self.assertIsNone(delivery.cancelled_at)
        self.assertFalse(delivery.status_history.filter(new_status="CANCELLED").exists())

    def test_duplicate_completion_requests_can_only_consume_otp_once(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        verification = self.generate_code(delivery)
        complete = self.separate_post("rider", self.rider_url(delivery, "complete"), {"otp": verification["otp"]})
        first, second = self.run_while_first_holds_transaction(complete, complete)
        self.assertEqual(first.status_code, 200)
        self.assert_error(second, 409, "verification_consumed")
        self.assert_current_state(delivery, Delivery.Status.DELIVERED, "AVAILABLE")
        self.assertEqual(DeliveryVerification.objects.get(pk=verification["id"]).status, "VERIFIED")
        self.assertEqual(delivery.status_history.filter(new_status="DELIVERED").count(), 1)

    def test_reservation_waits_for_completion_commit_before_reserving_rider(self):
        delivery, _ = self.assigned_delivery()
        self.at_dropoff(delivery)
        verification = self.generate_code(delivery)
        next_delivery = self.place_delivery("other_customer")
        candidate_job = DispatchJob.objects.get(delivery=next_delivery)
        now = timezone.now()
        candidate_job.attempt_count = 1
        set_job_state(candidate_job, DispatchJob.Status.CANDIDATE_READY)
        candidate_job.attempts.create(
            attempt_number=1,
            outcome=DispatchAttempt.Outcome.CANDIDATE_READY,
            search_radius_km=3,
            candidates_found=1,
            selected_rider=self.rider,
            estimated_pickup_seconds=100,
            started_at=now,
            completed_at=now,
        )
        with self.assertRaises(ReservationConflict) as blocked:
            reserve_rider(candidate_job.pk, self.rider.pk)
        self.assertEqual(blocked.exception.code, "rider_has_active_delivery")

        def assert_last_committed_state():
            self.assert_current_state(delivery, Delivery.Status.ARRIVED_AT_DROPOFF, "BUSY")
            self.assertFalse(candidate_job.reservations.exists())

        first, reservation = self.run_while_first_holds_transaction(
            self.separate_post("rider", self.rider_url(delivery, "complete"), {"otp": verification["otp"]}),
            lambda: reserve_rider(candidate_job.pk, self.rider.pk),
            during=assert_last_committed_state,
        )
        self.assertEqual(first.status_code, 200)
        self.assert_current_state(delivery, Delivery.Status.DELIVERED, "RESERVED")
        self.assertEqual(reservation.status, RiderReservation.Status.ACTIVE)
        self.assertEqual(reservation.rider_id, self.rider.pk)
        self.assertEqual(reservation.dispatch_job_id, candidate_job.pk)
        self.assertEqual(candidate_job.reservations.count(), 1)
