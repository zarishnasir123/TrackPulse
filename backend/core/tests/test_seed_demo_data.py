from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db.models import F, Sum
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from analytics.models import DailyAnalytics
from analytics.selectors import daily
from events.models import OutboxEvent
from orders.lifecycle import _NEXT_EXECUTION_STATUS, EXCEPTION_TRANSITIONS
from orders.models import Delivery, DeliveryStatusHistory, Order
from tracking.routing import GraphUnavailable


@override_settings(DEBUG=True)
class SeedDemoDataTests(TestCase):
    def seed(self, **options):
        output = StringIO()
        # Straight lines are good enough here, and loading the road network would take long.
        with patch("core.demo_history.RoutingService", side_effect=GraphUnavailable):
            call_command("seed_demo_data", days=10, orders_per_day=12, stdout=output, **options)
        return output.getvalue()

    def test_history_is_consistent(self):
        mine = User.objects.create_user(username="real_customer", email="real@example.test")
        today = timezone.localdate()
        DailyAnalytics.objects.create(date=today, total_orders=3)
        self.assertIn("orders", self.seed())

        self.assertGreater(Order.objects.count(), 60)
        self.assertFalse(Order.objects.filter(customer=mine).exists())
        self.assertFalse(User.objects.filter(username__startswith="demo_").exclude(password__startswith="!").exists())
        self.assertFalse(DeliveryStatusHistory.objects.filter(created_at__gt=timezone.now()).exists())
        # Nothing for Kafka, so the consumer cannot count these orders again.
        self.assertFalse(OutboxEvent.objects.exists())

        totals = DailyAnalytics.objects.aggregate(
            orders=Sum("total_orders"), completed=Sum("completed_deliveries"), cancelled=Sum("cancelled_orders"),
        )
        self.assertEqual(totals["orders"], Order.objects.count() + 3)
        self.assertEqual(totals["completed"], Delivery.objects.filter(status="DELIVERED").count())
        self.assertEqual(totals["cancelled"], Delivery.objects.filter(status="CANCELLED").count())
        days = daily(today - timedelta(days=9), today)["days"]
        self.assertEqual(sum(day["delivery_count"] for day in days), totals["completed"])

    def test_every_order_followed_the_real_state_machine(self):
        self.seed()
        for delivery in Delivery.objects.prefetch_related("status_history"):
            steps = list(delivery.status_history.all())
            self.assertEqual((steps[0].new_status, steps[-1].new_status), ("PLACED", delivery.status))
            for before, after in zip(steps, steps[1:]):
                self.assertEqual(after.previous_status, before.new_status)
                self.assertGreaterEqual(after.created_at, before.created_at)
                allowed = {_NEXT_EXECUTION_STATUS.get(before.new_status), *EXCEPTION_TRANSITIONS.get(before.new_status, ())}
                self.assertIn(after.new_status, {"ASSIGNED"} if before.new_status == "PLACED" and after.new_status != "CANCELLED" else allowed)
        self.assertFalse(Delivery.objects.filter(delivered_at__lt=F("picked_up_at")).exists())

    def test_demo_accounts_sign_in_only_with_a_password_that_the_developer_chose(self):
        mine = User.objects.create_user(username="demo_me", email="me@example.test", password="My-own-password-5")
        self.seed()
        with self.assertRaisesMessage(CommandError, "too short"):
            self.seed(password="short")
        orders = Order.objects.count()
        self.assertIn("can sign in now", self.seed(password="Demo-password-81"))
        self.assertEqual(Order.objects.count(), orders)
        self.assertTrue(User.objects.get(username="demo_dispatcher").check_password("Demo-password-81"))
        mine.refresh_from_db()
        self.assertTrue(mine.check_password("My-own-password-5"))

    def test_it_runs_only_once_and_never_in_production(self):
        self.seed()
        orders = Order.objects.count()
        with self.assertRaisesMessage(CommandError, "nothing was added"):
            self.seed()
        self.assertEqual(Order.objects.count(), orders)
        with override_settings(DEBUG=False), self.assertRaisesMessage(CommandError, "development only"):
            self.seed()
