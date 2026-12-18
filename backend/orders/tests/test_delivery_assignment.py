from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import RiderProfile, User
from orders.models import Delivery
from orders.services import create_order
from orders.tests.test_orders import ORDER_DATA


class DeliveryAssignmentConstraintTests(TestCase):
    active_statuses = (
        Delivery.Status.ASSIGNED,
        Delivery.Status.EN_ROUTE_TO_PICKUP,
        Delivery.Status.ARRIVED_AT_PICKUP,
        Delivery.Status.PICKED_UP,
        Delivery.Status.IN_TRANSIT,
        Delivery.Status.ARRIVED_AT_DROPOFF,
        Delivery.Status.DELIVERY_EXCEPTION,
        Delivery.Status.RETURN_REQUIRED,
        Delivery.Status.RETURNING,
    )

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="assignment_customer")
        cls.rider = RiderProfile.objects.create(
            user=User.objects.create_user(username="assignment_rider", role=User.Role.RIDER),
        )
        cls.other_rider = RiderProfile.objects.create(
            user=User.objects.create_user(username="assignment_other_rider", role=User.Role.RIDER),
        )
        cls.first = create_order(cls.customer, ORDER_DATA).delivery
        cls.second = create_order(cls.customer, ORDER_DATA).delivery
        cls.assigned_at = timezone.now()

    def update_assignment(self, delivery, rider, status, **timestamps):
        if status in (Delivery.Status.RETURN_REQUIRED, Delivery.Status.RETURNING, Delivery.Status.RETURNED):
            timestamps.setdefault("picked_up_at", self.assigned_at)
        Delivery.objects.filter(pk=delivery.pk).update(
            assigned_rider=rider, status=status, assigned_at=self.assigned_at, **timestamps
        )

    def test_each_ongoing_status_blocks_another_active_delivery_for_the_rider(self):
        for current_status in self.active_statuses:
            self.update_assignment(self.first, self.rider, current_status)
            for next_status in self.active_statuses:
                with self.subTest(current_status=current_status, next_status=next_status):
                    with self.assertRaises(IntegrityError), transaction.atomic():
                        self.update_assignment(self.second, self.rider, next_status)

    def test_different_riders_can_each_have_an_active_delivery(self):
        self.update_assignment(self.first, self.rider, Delivery.Status.ASSIGNED)
        self.update_assignment(self.second, self.other_rider, Delivery.Status.ASSIGNED)
        self.assertEqual(
            set(Delivery.objects.filter(status=Delivery.Status.ASSIGNED).values_list("assigned_rider", flat=True)),
            {self.rider.pk, self.other_rider.pk},
        )

    def test_completed_and_cancelled_deliveries_keep_the_rider_without_blocking_assignment(self):
        completed_at = timezone.now()
        self.update_assignment(self.first, self.rider, Delivery.Status.DELIVERED, delivered_at=completed_at)
        self.update_assignment(self.second, self.rider, Delivery.Status.CANCELLED, cancelled_at=completed_at)
        new_delivery = create_order(self.customer, ORDER_DATA).delivery
        self.update_assignment(new_delivery, self.rider, Delivery.Status.ASSIGNED)
        self.assertEqual(self.rider.assigned_deliveries.count(), 3)
