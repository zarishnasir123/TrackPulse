from functools import partial

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from live.broadcast import broadcast_operations_change

from .models import DailyAnalytics


def count_order(event):
    _increment("total_orders", event)


def count_cancelled_order(event):
    _increment("cancelled_orders", event)


def count_assignment(event):
    _increment("assigned_deliveries", event)


def count_completed_delivery(event):
    _increment("completed_deliveries", event)


def _increment(field, event):
    """Add one on the day the event happened, even when it is processed later.

    F() lets PostgreSQL do the addition, so two consumers cannot overwrite each other's count.
    """
    date = timezone.localdate(event.occurred_at)
    DailyAnalytics.objects.get_or_create(date=date)
    DailyAnalytics.objects.filter(date=date).update(**{field: F(field) + 1})
    transaction.on_commit(partial(broadcast_operations_change, "analytics", event.payload["order_id"]), robust=True)
