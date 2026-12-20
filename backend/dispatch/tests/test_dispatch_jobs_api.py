import json
from datetime import timedelta

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import RiderProfile, User
from accounts.services import start_session
from dispatch.models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation
from dispatch.selectors import dispatch_jobs, serialize_job
from orders.models import Delivery
from orders.services import cancel_order, create_order


TEST_PASSWORD = "Dispatch-API-example-81!"
ORDER_DATA = {
    "pickup_address": "Sample pickup",
    "pickup_latitude": "32.191000",
    "pickup_longitude": "74.198000",
    "dropoff_address": "Sample drop-off",
    "dropoff_latitude": "32.187700",
    "dropoff_longitude": "74.194500",
}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DispatchJobApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dispatcher = cls.create_user("dispatcher", User.Role.DISPATCHER)
        cls.admin = cls.create_user("admin", User.Role.ADMIN)
        cls.customer = cls.create_user("customer", User.Role.CUSTOMER)
        cls.rider_user = cls.create_user("rider", User.Role.RIDER)
        cls.job = create_order(cls.customer, ORDER_DATA).delivery.dispatch_jobs.get()

    @staticmethod
    def create_user(username, role):
        return User.objects.create_user(
            username=username, email=f"{username}@example.test", password=TEST_PASSWORD, role=role
        )

    def client_for(self, user):
        _, pair = start_session(user.email, TEST_PASSWORD, "Dispatch test")
        return Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION=f"Bearer {pair.access_token}")

    def post_retry(self, client, job_id, data=None):
        csrf = client.get(reverse("accounts:csrf")).json()["csrf_token"]
        return client.post(
            reverse("dispatch:job-retry", args=[job_id]),
            {"reason": "Retry after a rider came online."} if data is None else data,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    def escalate_job(self):
        deadline = timezone.now() - timedelta(seconds=1)
        DispatchJob.objects.filter(pk=self.job.pk).update(
            status=DispatchJob.Status.ESCALATED, next_retry_at=None, deadline_at=deadline
        )
        return deadline

    def test_access_requires_a_dispatcher_and_retry_requires_csrf(self):
        no_auth = Client(enforce_csrf_checks=True)
        for client, expected in (
            (no_auth, 401), (self.client_for(self.admin), 403),
            (self.client_for(self.customer), 403), (self.client_for(self.rider_user), 403),
        ):
            with self.subTest(expected=expected):
                for url in (
                    reverse("dispatch:jobs"), reverse("dispatch:escalated"),
                    reverse("dispatch:job", args=[self.job.pk]),
                    reverse("dispatch:job-attempts", args=[self.job.pk]),
                ):
                    self.assertEqual(client.get(url).status_code, expected)
                self.assertEqual(self.post_retry(client, self.job.pk).status_code, expected)

        client = self.client_for(self.dispatcher)
        no_csrf = client.post(
            reverse("dispatch:job-retry", args=[self.job.pk]),
            {"reason": "Retry this job."},
            content_type="application/json",
        )
        self.assertEqual(no_csrf.status_code, 403)
        self.assertFalse(self.job.interventions.exists())

    def test_job_filters_and_escalated_queue_are_paginated(self):
        pending = create_order(self.customer, ORDER_DATA).delivery.dispatch_jobs.get()
        self.escalate_job()
        client = self.client_for(self.dispatcher)
        response = client.get(reverse("dispatch:jobs"), {"page_size": 1})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["results"][0]["id"], pending.pk)

        filtered = client.get(reverse("dispatch:jobs"), {"status": "ESCALATED"}).json()
        escalated = client.get(reverse("dispatch:escalated")).json()
        self.assertEqual(filtered, escalated)
        self.assertEqual([job["id"] for job in escalated["results"]], [self.job.pk])

        def listed(**filters):
            return [job["id"] for job in client.get(reverse("dispatch:jobs"), filters).json()["results"]]

        self.assertEqual(listed(order_id=pending.delivery.order_id), [pending.pk])
        self.assertEqual(listed(group="open"), [pending.pk, self.job.pk])
        cancel_order(self.customer, pending.delivery.order_id)
        self.assertEqual(listed(group="open"), [self.job.pk])

        invalid = client.get(reverse("dispatch:jobs"), {"status": "UNKNOWN"})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("status", invalid.json()["error"]["fields"])

    def test_job_details_and_attempt_history_expose_selected_rider(self):
        now = timezone.now()
        rider = RiderProfile.objects.create(user=self.rider_user)
        search_history = [
            {"radius": 3, "candidates_found": 0},
            {"radius": 6, "candidates_found": 2},
        ]
        DispatchAttempt.objects.create(
            dispatch_job=self.job, attempt_number=2, outcome=DispatchAttempt.Outcome.CANDIDATE_READY,
            started_at=now, completed_at=now, search_radius_km=6, candidates_found=2, selected_rider=rider,
            estimated_pickup_seconds=421, search_history=search_history,
        )
        DispatchAttempt.objects.create(
            dispatch_job=self.job, attempt_number=1, outcome=DispatchAttempt.Outcome.NO_CANDIDATES,
            started_at=now - timedelta(seconds=15), completed_at=now - timedelta(seconds=14), search_radius_km=10,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(
            status=DispatchJob.Status.CANDIDATE_READY, attempt_count=2, next_retry_at=None
        )
        client = self.client_for(self.dispatcher)
        detail = client.get(reverse("dispatch:job", args=[self.job.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertIsNone(detail.json()["last_intervention"])
        self.assertIsNone(detail.json()["latest_offer"])
        job = detail.json()["job"]
        self.assertEqual(job["status"], "CANDIDATE_READY")
        self.assertEqual(job["delivery_status"], "PLACED")
        self.assertEqual(job["selected_rider_id"], rider.pk)
        self.assertEqual(job["selected_rider"], {
            "id": rider.pk, "name": self.rider_user.username, "estimated_pickup_minutes": 7.02,
        })
        self.assertNotIn("claim_token", job)
        self.assertNotIn("lease_expires_at", job)

        history = client.get(reverse("dispatch:job-attempts", args=[self.job.pk])).json()
        self.assertEqual(history["count"], 2)
        self.assertEqual([attempt["attempt_number"] for attempt in history["results"]], [1, 2])
        self.assertEqual(history["results"][1]["selected_rider_id"], rider.pk)
        self.assertEqual(history["results"][1]["search_radius_km"], 6)
        self.assertEqual(history["results"][1]["search_history"], search_history)
        self.assertEqual(history["results"][0]["search_history"], [])

    def test_job_detail_handles_no_candidate_and_an_older_candidate_without_eta(self):
        client = self.client_for(self.dispatcher)
        url = reverse("dispatch:job", args=[self.job.pk])
        self.assertIsNone(client.get(url).json()["job"]["selected_rider"])

        now = timezone.now()
        rider = RiderProfile.objects.create(user=self.rider_user)
        DispatchAttempt.objects.create(
            dispatch_job=self.job, attempt_number=1, outcome=DispatchAttempt.Outcome.CANDIDATE_READY,
            started_at=now, completed_at=now, search_radius_km=3, candidates_found=1, selected_rider=rider,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(
            status=DispatchJob.Status.CANDIDATE_READY, attempt_count=1, next_retry_at=None
        )
        selected_rider = client.get(url).json()["job"]["selected_rider"]
        self.assertEqual(selected_rider["id"], rider.pk)
        self.assertIsNone(selected_rider["estimated_pickup_minutes"])

    def test_waiting_and_assigned_jobs_show_the_effective_rider(self):
        now = timezone.now()
        previous_rider = RiderProfile.objects.create(user=self.rider_user)
        current_user = self.create_user("current-rider", User.Role.RIDER)
        current_rider = RiderProfile.objects.create(user=current_user)
        DispatchAttempt.objects.create(
            dispatch_job=self.job, attempt_number=1, outcome=DispatchAttempt.Outcome.CANDIDATE_READY,
            started_at=now, completed_at=now, search_radius_km=3, candidates_found=1, selected_rider=previous_rider,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(
            status=DispatchJob.Status.WAITING_FOR_RESPONSE, attempt_count=1, next_retry_at=None
        )
        stale = RiderReservation.objects.create(
            rider=previous_rider, dispatch_job=self.job, status=RiderReservation.Status.RELEASED,
            reserved_at=now - timedelta(minutes=1), expires_at=now - timedelta(seconds=30),
            released_at=now - timedelta(seconds=45),
        )
        DeliveryOffer.objects.create(
            reservation=stale, status=DeliveryOffer.Status.REJECTED, pickup_distance_km=1.2,
            estimated_duration_seconds=240, offered_at=stale.reserved_at, expires_at=stale.expires_at,
            responded_at=stale.released_at, rejection_reason="Private remark",
        )
        live = RiderReservation.objects.create(
            rider=current_rider, dispatch_job=self.job, reserved_at=now, expires_at=now + timedelta(seconds=25),
        )
        offer = DeliveryOffer.objects.create(
            reservation=live, pickup_distance_km=2.4, estimated_duration_seconds=360,
            offered_at=live.reserved_at, expires_at=live.expires_at,
        )

        client = self.client_for(self.dispatcher)
        detail_url = reverse("dispatch:job", args=[self.job.pk])
        detail = client.get(detail_url).json()
        self.assertEqual(detail["job"]["selected_rider"], {
            "id": current_rider.pk, "name": current_user.username, "estimated_pickup_minutes": 6.0,
        })
        self.assertEqual(detail["job"]["selected_rider_id"], current_rider.pk)
        self.assertEqual(detail["latest_offer"]["id"], str(offer.pk))
        self.assertEqual(detail["latest_offer"]["rider_id"], current_rider.pk)
        self.assertEqual(detail["latest_offer"]["status"], DeliveryOffer.Status.PENDING)
        self.assertIsNone(detail["latest_offer"]["responded_at"])
        self.assertEqual(set(detail["latest_offer"]), {"id", "status", "rider_id", "expires_at", "responded_at"})
        self.assertIsNone(detail["last_intervention"])
        waiting = client.get(reverse("dispatch:jobs"), {"status": "WAITING_FOR_RESPONSE"}).json()["results"]
        self.assertEqual(waiting[0]["selected_rider_id"], current_rider.pk)
        self.assertNotIn("latest_offer", waiting[0])

        Delivery.objects.filter(pk=self.job.delivery_id).update(
            status=Delivery.Status.ASSIGNED, assigned_rider=current_rider, assigned_at=now,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(status=DispatchJob.Status.ASSIGNED)
        RiderReservation.objects.filter(pk=live.pk).update(
            status=RiderReservation.Status.CONSUMED, released_at=now,
        )
        DeliveryOffer.objects.filter(pk=offer.pk).update(status=DeliveryOffer.Status.ACCEPTED, responded_at=now)

        assigned = client.get(detail_url).json()
        self.assertEqual(assigned["job"]["selected_rider"], detail["job"]["selected_rider"])
        self.assertEqual(assigned["job"]["delivery_status"], Delivery.Status.ASSIGNED)
        self.assertEqual(assigned["latest_offer"]["status"], DeliveryOffer.Status.ACCEPTED)
        self.assertTrue(assigned["latest_offer"]["responded_at"])

    def test_assigned_job_uses_delivery_rider_when_an_offer_is_absent(self):
        rider = RiderProfile.objects.create(user=self.rider_user)
        Delivery.objects.filter(pk=self.job.delivery_id).update(
            status=Delivery.Status.ASSIGNED, assigned_rider=rider, assigned_at=timezone.now(),
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(status=DispatchJob.Status.ASSIGNED, next_retry_at=None)
        create_order(self.customer, ORDER_DATA)

        client = self.client_for(self.dispatcher)
        detail = client.get(reverse("dispatch:job", args=[self.job.pk])).json()
        self.assertEqual(detail["job"]["selected_rider"], {
            "id": rider.pk, "name": self.rider_user.username, "estimated_pickup_minutes": None,
        })
        self.assertIsNone(detail["latest_offer"])
        with self.assertNumQueries(1):
            jobs = {job.pk: serialize_job(job) for job in dispatch_jobs()}
        self.assertEqual(jobs[self.job.pk]["selected_rider_id"], rider.pk)


    def test_retry_validates_state_and_input_and_handles_missing_jobs(self):
        client = self.client_for(self.dispatcher)
        for data, invalid_field in (
            ({}, "reason"),
            ({"reason": "   "}, "reason"),
            ({"reason": 1}, "reason"),
            ({"reason": "x" * 501}, "reason"),
            ({"reason": "valid", "status": "PENDING"}, "status"),
        ):
            with self.subTest(field=invalid_field, data_type=type(data.get("reason"))):
                response = self.post_retry(client, self.job.pk, data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(invalid_field, response.json()["error"]["fields"])

        response = self.post_retry(client, self.job.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "dispatch_conflict")
        self.assertFalse(self.job.interventions.exists())

        missing = self.job.pk + 10_000
        for name in ("dispatch:job", "dispatch:job-attempts"):
            response = client.get(reverse(name, args=[missing]))
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["error"]["code"], "resource_not_found")
        self.assertEqual(self.post_retry(client, missing).status_code, 404)

    def test_escalated_retry_requeues_once_keeps_history_and_records_actor(self):
        deadline = self.escalate_job()
        DispatchAttempt.objects.create(
            dispatch_job=self.job, attempt_number=1, outcome=DispatchAttempt.Outcome.NO_CANDIDATES,
            started_at=deadline - timedelta(seconds=5), completed_at=deadline, search_radius_km=10,
        )
        DispatchJob.objects.filter(pk=self.job.pk).update(attempt_count=1)
        client = self.client_for(self.dispatcher)

        response = self.post_retry(client, self.job.pk, {"reason": "  A new rider is available.  "})
        self.assertEqual(response.status_code, 202)
        job = response.json()["job"]
        self.assertEqual(job["status"], "PENDING")
        self.assertEqual(job["mode"], "AUTOMATIC")
        self.assertEqual(job["attempt_count"], 1)

        self.job.refresh_from_db()
        self.assertGreater(self.job.deadline_at, deadline)
        self.assertIsNotNone(self.job.next_retry_at)
        self.assertEqual(self.job.attempts.count(), 1)
        event = self.job.interventions.get()
        self.assertEqual(event.actor_id, self.dispatcher.pk)
        self.assertEqual(event.reason, "A new rider is available.")
        self.assertGreater(event.created_at, deadline)
        audit = client.get(reverse("dispatch:job", args=[self.job.pk])).json()["last_intervention"]
        self.assertEqual(audit["dispatch_job_id"], self.job.pk)
        self.assertEqual(audit["actor_id"], self.dispatcher.pk)
        self.assertEqual(audit["action"], "dispatch.retry_requested")
        self.assertEqual(audit["previous_status"], "ESCALATED")
        self.assertEqual(audit["new_status"], "PENDING")
        self.assertEqual(audit["reason"], event.reason)
        self.assertTrue(audit["created_at"])
        self.assertEqual(self.post_retry(client, self.job.pk).status_code, 409)
        self.assertEqual(self.job.interventions.count(), 1)


class DispatchJobDocumentationTests(SimpleTestCase):
    def test_schema_matches_dispatch_job_routes_and_security(self):
        response = self.client.get(reverse("core:openapi-schema"))
        try:
            schema = json.loads(b"".join(response.streaming_content))
        finally:
            response.close()
        for name, arguments, method in (
            ("dispatch:jobs", [], "get"),
            ("dispatch:job", [98], "get"),
            ("dispatch:job-attempts", [98], "get"),
            ("dispatch:escalated", [], "get"),
            ("dispatch:job-retry", [98], "post"),
        ):
            with self.subTest(endpoint=name):
                path = reverse(name, args=arguments).replace("/98/", "/{id}/")
                operation = schema["paths"][path][method]
                expected_security = {"bearerAuth": []}
                if method == "post":
                    expected_security["csrfToken"] = []
                    self.assertIn("202", operation["responses"])
                    self.assertNotIn("200", operation["responses"])
                    request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
                    self.assertEqual(request_schema["$ref"], "#/components/schemas/DispatchRetryRequest")
                self.assertEqual(operation["security"], [expected_security])
