from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from threading import Barrier

from django.db import connection
from django.test import TestCase, TransactionTestCase

from analytics.handlers import count_order
from analytics.models import DailyAnalytics
from events.event_types import AggregateType, EventType
from events.factory import build_event


def order_created(occurred_at):
    return build_event(
        event_type=EventType.ORDER_CREATED, aggregate_type=AggregateType.ORDER, aggregate_id=101,
        payload={"order_id": 101, "customer_id": 5}, occurred_at=occurred_at,
    )


class DailyAnalyticsTests(TestCase):
    def test_event_counts_on_its_local_day_even_when_it_is_processed_later(self):
        # 19:30 UTC is already half past midnight of the next day in Karachi.
        count_order(order_created(datetime(2026, 12, 20, 19, 30, tzinfo=UTC)))
        self.assertEqual(
            list(DailyAnalytics.objects.values_list("date", "total_orders")), [(date(2026, 12, 21), 1)],
        )


class ConcurrentCountingTests(TransactionTestCase):
    def test_consumers_counting_at_once_lose_nothing(self):
        barrier = Barrier(4)

        def work(_):
            try:
                barrier.wait()
                for _ in range(10):
                    count_order(order_created(datetime(2026, 12, 20, 6, tzinfo=UTC)))
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(work, range(4)))
        self.assertEqual(DailyAnalytics.objects.get().total_orders, 40)
