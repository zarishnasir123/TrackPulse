from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import RiderProfile, User
from events.event_types import AggregateType, EventType
from events.factory import build_event, build_rider_location_updated_event
from orders.services import create_order
from orders.tests.test_orders import ORDER_DATA
from tracking import handlers
from tracking.models import DeliveryTracking
from tracking.positions import RiderPosition


@override_settings(TRACKPULSE_LOCATION_HISTORY_SECONDS=30)
class DeliveryTrackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(username="tracked_customer", email="tracked@example.test")
        cls.order = create_order(cls.customer, ORDER_DATA)
        cls.riders = [
            RiderProfile.objects.create(user=User.objects.create_user(
                username=f"tracked_rider_{number}", email=f"tracked-rider-{number}@example.test", role=User.Role.RIDER,
            ))
            for number in range(2)
        ]
        cls.start = timezone.now()

    def at(self, minutes):
        return self.start + timedelta(minutes=minutes)

    def status(self, event_type, minutes, rider=0):
        return build_event(
            event_type=event_type, aggregate_type=AggregateType.DELIVERY, aggregate_id=self.order.delivery.pk,
            payload={
                "delivery_id": self.order.delivery.pk, "order_id": self.order.pk,
                "customer_id": self.customer.pk, "rider_id": self.riders[rider].pk,
            },
            occurred_at=self.at(minutes),
        )

    def gps(self, latitude, minutes, rider=0):
        handlers.track_rider_location(build_rider_location_updated_event(RiderPosition(
            rider_id=self.riders[rider].pk, latitude=latitude, longitude=74.1945,
            recorded_at=self.at(minutes), received_at=self.at(minutes),
        )))

    def latitude(self):
        value = DeliveryTracking.objects.get().latitude
        return None if value is None else float(value)

    def test_older_position_never_replaces_a_newer_one(self):
        handlers.track_rider_assigned(self.status(EventType.DELIVERY_ASSIGNED, 1))
        self.gps(32.20, 5)
        self.gps(32.10, 3)
        self.assertEqual(self.latitude(), 32.20)
        self.gps(32.30, 6)
        self.assertEqual(self.latitude(), 32.30)

    def test_older_status_never_replaces_a_newer_one(self):
        handlers.track_picked_up(self.status(EventType.DELIVERY_PICKED_UP, 5))
        handlers.track_rider_assigned(self.status(EventType.DELIVERY_ASSIGNED, 1))
        tracking = DeliveryTracking.objects.get()
        self.assertEqual((tracking.status, tracking.status_changed_at), ("PICKED_UP", self.at(5)))

    def test_second_rider_does_not_inherit_the_first_riders_position(self):
        handlers.track_rider_assigned(self.status(EventType.DELIVERY_ASSIGNED, 1))
        self.gps(32.20, 2)
        handlers.track_rider_assigned(self.status(EventType.DELIVERY_ASSIGNED, 3, rider=1))
        self.assertIsNone(self.latitude())
        self.gps(32.21, 4, rider=0)
        self.assertIsNone(self.latitude())
        self.gps(32.50, 4, rider=1)
        self.assertEqual(self.latitude(), 32.50)

    def test_position_is_frozen_after_delivery(self):
        handlers.track_rider_assigned(self.status(EventType.DELIVERY_ASSIGNED, 1))
        self.gps(32.20, 2)
        handlers.track_delivered(self.status(EventType.DELIVERY_DELIVERED, 3))
        self.gps(32.90, 4)
        self.assertEqual(self.latitude(), 32.20)
