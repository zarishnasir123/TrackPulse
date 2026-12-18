from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import RiderProfile, User
from orders.delivery_transitions import transition_delivery
from orders.lifecycle import InvalidDeliveryTransition
from orders.models import Delivery, DeliveryStatusHistory
from orders.services import create_order

from .test_orders import ORDER_DATA


EXECUTION_STEPS = (
    Delivery.Status.EN_ROUTE_TO_PICKUP,
    Delivery.Status.ARRIVED_AT_PICKUP,
    Delivery.Status.PICKED_UP,
    Delivery.Status.IN_TRANSIT,
    Delivery.Status.ARRIVED_AT_DROPOFF,
    Delivery.Status.DELIVERED,
)


def create_assigned_delivery(username_prefix):
    created_at = timezone.now()
    customer = User.objects.create_user(username=f"{username_prefix}-customer")
    actor = User.objects.create_user(username=f"{username_prefix}-rider", role=User.Role.RIDER)
    rider = RiderProfile.objects.create(
        user=actor, is_online=True, availability_status=RiderProfile.AvailabilityStatus.BUSY,
    )
    with patch("django.utils.timezone.now", return_value=created_at):
        delivery = create_order(customer, ORDER_DATA).delivery
    assigned_at = created_at + timedelta(microseconds=1)
    delivery.assigned_rider = rider
    delivery.assigned_at = assigned_at
    delivery.status = Delivery.Status.ASSIGNED
    delivery.save(update_fields=("assigned_rider", "assigned_at", "status"))
    DeliveryStatusHistory.objects.create(
        delivery=delivery,
        previous_status=Delivery.Status.PLACED,
        new_status=Delivery.Status.ASSIGNED,
        actor=actor,
        source=DeliveryStatusHistory.Source.RIDER,
        created_at=assigned_at,
    )
    return customer, actor, rider, delivery


class DeliveryTransitionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer, cls.actor, cls.rider, cls.delivery = create_assigned_delivery("delivery-transition")
        cls.other_rider = User.objects.create_user(username="other-transition-rider", role=User.Role.RIDER)
        RiderProfile.objects.create(user=cls.other_rider)
        cls.dispatcher = User.objects.create_user(username="transition-dispatcher", role=User.Role.DISPATCHER)

    def advance(self, status, *, moment=None, **audit_fields):
        with patch("django.utils.timezone.now", return_value=moment or self.delivery.assigned_at + timedelta(seconds=1)):
            return transition_delivery(self.delivery.pk, status, actor=self.actor, **audit_fields)

    def assert_still_assigned(self):
        self.delivery.refresh_from_db()
        self.rider.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.ASSIGNED)
        self.assertIsNone(self.delivery.picked_up_at)
        self.assertIsNone(self.delivery.delivered_at)
        self.assertEqual(self.rider.availability_status, RiderProfile.AvailabilityStatus.BUSY)
        self.assertEqual(self.delivery.status_history.count(), 2)

    def test_all_steps_append_ordered_history_and_release_rider_on_delivery(self):
        expected_moments = []
        for position, status in enumerate(EXECUTION_STEPS, start=1):
            with self.subTest(status=status):
                moment = self.delivery.assigned_at + timedelta(seconds=position)
                expected_moments.append(moment)
                result = self.advance(status, moment=moment)
                self.assertIsInstance(result, Delivery)
                self.assertEqual(result.pk, self.delivery.pk)
                self.assertEqual(result.status, status)
                self.rider.refresh_from_db()
                expected_capacity = (
                    RiderProfile.AvailabilityStatus.AVAILABLE if status == Delivery.Status.DELIVERED
                    else RiderProfile.AvailabilityStatus.BUSY
                )
                self.assertEqual(self.rider.availability_status, expected_capacity)

        history = list(self.delivery.status_history.all())
        initial, assignment, *executed = history
        self.assertEqual(initial.source, DeliveryStatusHistory.Source.CUSTOMER)
        self.assertEqual(initial.actor_id, self.customer.pk)
        self.assertIsNone(initial.previous_status)
        self.assertEqual(initial.new_status, Delivery.Status.PLACED)
        self.assertEqual(assignment.new_status, Delivery.Status.ASSIGNED)
        self.assertEqual([event.previous_status for event in executed], [Delivery.Status.ASSIGNED, *EXECUTION_STEPS[:-1]])
        self.assertEqual([event.new_status for event in executed], list(EXECUTION_STEPS))
        self.assertEqual([event.created_at for event in executed], expected_moments)
        self.assertTrue(all(event.actor_id == self.actor.pk for event in executed))
        self.assertTrue(all(event.source == DeliveryStatusHistory.Source.RIDER for event in executed))
        self.assertTrue(all(isinstance(event.event_id, UUID) for event in history))
        self.assertEqual(len({event.event_id for event in history}), len(history))

        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.DELIVERED)
        self.assertEqual(self.delivery.picked_up_at, expected_moments[2])
        self.assertEqual(self.delivery.delivered_at, expected_moments[-1])
        self.assertEqual(self.delivery.assigned_rider_id, self.rider.pk)

    def test_transition_persists_optional_audit_payload(self):
        changed_at = self.delivery.assigned_at + timedelta(seconds=3)
        metadata = {"verification": {"method": "test"}, "flags": ["sample"]}
        self.advance(
            Delivery.Status.EN_ROUTE_TO_PICKUP, moment=changed_at, latitude=32.191, longitude=74.198,
            reason="Synthetic test reason", metadata=metadata,
        )

        event = self.delivery.status_history.get(new_status=Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(event.delivery_id, self.delivery.pk)
        self.assertEqual(event.previous_status, Delivery.Status.ASSIGNED)
        self.assertEqual(event.actor_id, self.actor.pk)
        self.assertEqual(event.source, DeliveryStatusHistory.Source.RIDER)
        self.assertEqual(event.latitude, 32.191)
        self.assertEqual(event.longitude, 74.198)
        self.assertEqual(event.reason, "Synthetic test reason")
        self.assertEqual(event.metadata, metadata)
        self.assertEqual(event.created_at, changed_at)

    def test_invalid_coordinate_snapshot_rolls_back_transition(self):
        for latitude, longitude in ((32.191, None), (None, 74.198), (91, 74.198), (32.191, 181)):
            with self.subTest(latitude=latitude, longitude=longitude):
                with self.assertRaises(IntegrityError):
                    self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP, latitude=latitude, longitude=longitude)
                self.assert_still_assigned()

    def test_wrong_role_other_rider_and_missing_actor_are_denied(self):
        for actor in (self.customer, self.dispatcher, self.other_rider, None):
            with self.subTest(actor=actor):
                with self.assertRaises(PermissionDenied):
                    transition_delivery(self.delivery.pk, Delivery.Status.EN_ROUTE_TO_PICKUP, actor=actor)
        self.assert_still_assigned()

    def test_unassigned_delivery_is_denied(self):
        unassigned = create_order(self.customer, ORDER_DATA).delivery
        with self.assertRaises(PermissionDenied):
            transition_delivery(unassigned.pk, Delivery.Status.EN_ROUTE_TO_PICKUP, actor=self.actor)

        unassigned.refresh_from_db()
        self.assertEqual(unassigned.status, Delivery.Status.PLACED)
        self.assertEqual(unassigned.status_history.count(), 1)

    def test_inactive_assigned_rider_cannot_transition_with_stale_actor_instance(self):
        User.objects.filter(pk=self.actor.pk).update(is_active=False)

        with self.assertRaises(PermissionDenied):
            self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP)

        self.assert_still_assigned()

    def test_skip_unknown_status_and_backward_move_append_no_events(self):
        for target in (Delivery.Status.PICKED_UP, Delivery.Status.DELIVERED, "INVALID_STATUS"):
            with self.subTest(target=target):
                with self.assertRaises(InvalidDeliveryTransition):
                    self.advance(target)
        self.assert_still_assigned()

        self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP)
        with self.assertRaises(InvalidDeliveryTransition):
            self.advance(Delivery.Status.ASSIGNED)

        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(self.delivery.status_history.count(), 3)

    def test_history_insert_failure_rolls_back_delivery_state(self):
        with patch.object(
            DeliveryStatusHistory, "save", autospec=True, side_effect=RuntimeError("Synthetic history insert failure"),
        ) as save:
            with self.assertRaisesMessage(RuntimeError, "Synthetic history insert failure"):
                self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP)

        save.assert_called_once()
        self.assert_still_assigned()

    def test_duplicate_action_preserves_original_event_timestamp_and_payload(self):
        first_change = self.delivery.assigned_at + timedelta(seconds=1)
        self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP, moment=first_change, reason="First attempt")
        first_event = self.delivery.status_history.get(new_status=Delivery.Status.EN_ROUTE_TO_PICKUP)

        result = self.advance(
            Delivery.Status.EN_ROUTE_TO_PICKUP,
            moment=first_change + timedelta(seconds=5),
            reason="Repeated request",
        )

        self.assertEqual(result.status, Delivery.Status.EN_ROUTE_TO_PICKUP)
        repeat_event = self.delivery.status_history.get(new_status=Delivery.Status.EN_ROUTE_TO_PICKUP)
        self.assertEqual(repeat_event.event_id, first_event.event_id)
        self.assertEqual(repeat_event.created_at, first_change)
        self.assertEqual(repeat_event.reason, "First attempt")
        self.assertEqual(self.delivery.status_history.count(), 3)

    def test_other_rider_cannot_replay_a_successful_action(self):
        self.advance(Delivery.Status.EN_ROUTE_TO_PICKUP)
        with self.assertRaises(PermissionDenied):
            transition_delivery(self.delivery.pk, Delivery.Status.EN_ROUTE_TO_PICKUP, actor=self.other_rider)

        self.assertEqual(self.delivery.status_history.count(), 3)


@skipUnless(connection.vendor == "postgresql", "Transition concurrency uses separate PostgreSQL connections.")
class DeliveryTransitionConcurrencyTests(TransactionTestCase):
    def test_simultaneous_duplicate_transition_appends_one_history_event(self):
        _, actor, _, delivery = create_assigned_delivery("concurrent-transition")
        barrier = Barrier(2)
        target = Delivery.Status.EN_ROUTE_TO_PICKUP

        def advance_in_new_connection():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pid = cursor.fetchone()[0]
                connection_actor = User.objects.get(pk=actor.pk)
                barrier.wait(timeout=5)
                outcome = transition_delivery(delivery.pk, target, actor=connection_actor)
                return backend_pid, outcome.pk, outcome.status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            calls = [executor.submit(advance_in_new_connection) for _ in range(2)]
            first, second = [call.result(timeout=12) for call in calls]

        self.assertNotEqual(first[0], second[0])
        self.assertEqual(first[1:], (delivery.pk, target))
        self.assertEqual(second[1:], (delivery.pk, target))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, target)
        event = delivery.status_history.get(new_status=target)
        self.assertEqual(event.previous_status, Delivery.Status.ASSIGNED)
        self.assertEqual(event.actor_id, actor.pk)
        self.assertEqual(delivery.status_history.count(), 3)
