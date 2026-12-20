"""Numbers for the dispatchers' charts.

Order totals per day come from DailyAnalytics, which the Kafka consumer counts. Times, outcomes and
rider figures are read from the tables that already hold them, so nothing is stored twice.

Averages are never averaged again. Every answer has a sum and a count, and whoever combines several
days divides the total sum by the total count.
"""
from datetime import datetime, time, timedelta

from django.db.models import Count, DurationField, Exists, ExpressionWrapper, F, Max, OuterRef, Q, Sum
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay, TruncDate
from django.utils import timezone

from accounts.models import RiderProfile, User
from dispatch.models import DeliveryOffer, DispatchIntervention, DispatchJob
from events.consumer_groups import CONSUMER_GROUPS
from events.models import OutboxEvent, ProcessedEvent
from orders.lifecycle import ACTIVE_DELIVERY_STATUSES, DeliveryStatus
from orders.models import Delivery

from .models import DailyAnalytics

ANALYTICS_GROUP = "trackpulse-analytics-v1"
OPEN_STATUSES = (DeliveryStatus.PLACED, *ACTIVE_DELIVERY_STATUSES)


def period(start, end):
    """Turn two local calendar days into a range of moments that includes both days."""
    return (
        timezone.make_aware(datetime.combine(start, time.min)),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)),
    )


def overview():
    """The state of the operation right now, with average times of the last seven days."""
    now = timezone.now()
    today = timezone.localdate(now)
    totals = DailyAnalytics.objects.filter(date=today).first() or DailyAnalytics(date=today)
    by_status = dict(Delivery.objects.order_by().values_list("status").annotate(Count("pk")))
    jobs = dict(DispatchJob.objects.order_by().values_list("status").annotate(Count("pk")))
    riders = RiderProfile.objects.filter(user__is_active=True, user__role=User.Role.RIDER)
    online = dict(riders.filter(is_online=True).order_by().values_list("availability_status").annotate(Count("pk")))
    recent = Delivery.objects.filter(assigned_at__gte=now - timedelta(days=7))
    return {
        "generated_at": now,
        "today": {
            "date": today,
            "orders": totals.total_orders,
            "completed": totals.completed_deliveries,
            "cancelled": totals.cancelled_orders,
        },
        "orders": {
            "total": sum(by_status.values()),
            "active": sum(by_status.get(status, 0) for status in OPEN_STATUSES),
            "by_status": {status: by_status.get(status, 0) for status in DeliveryStatus.values},
        },
        "riders": {
            "available": online.get("AVAILABLE", 0),
            "reserved": online.get("RESERVED", 0),
            "busy": online.get("BUSY", 0),
            "offline": riders.filter(is_online=False).count(),
        },
        "jobs": {status: jobs.get(status, 0) for status in DispatchJob.Status.values},
        "dispatch_time": _time_of(recent, "assigned_at", "order__created_at"),
        "delivery_time": _time_of(recent.filter(delivered_at__isnull=False), "delivered_at", "assigned_at"),
        "pipeline": _pipeline(),
    }


def daily(start, end):
    """One entry per day, also for days without any order."""
    first, last = period(start, end)
    days = {
        start + timedelta(days=offset): {
            "orders": 0, "completed": 0, "cancelled": 0, "assignments": 0,
            "delivery_seconds": 0, "delivery_count": 0, "dispatch_seconds": 0, "dispatch_count": 0,
            "cohort_orders": 0, "cohort_delivered": 0, "cohort_closed": 0,
            "jobs": 0, "jobs_assigned": 0, "retries": 0, "escalations": 0,
        }
        for offset in range((end - start).days + 1)
    }
    for totals in DailyAnalytics.objects.filter(date__range=(start, end)):
        days[totals.date].update(
            orders=totals.total_orders, completed=totals.completed_deliveries,
            cancelled=totals.cancelled_orders, assignments=totals.assigned_deliveries,
        )

    for name, field, since in (("delivery", "delivered_at", "assigned_at"), ("dispatch", "assigned_at", "order__created_at")):
        rows = (
            Delivery.objects.filter(**{f"{field}__gte": first, f"{field}__lt": last}, assigned_at__isnull=False)
            .annotate(day=TruncDate(field)).order_by().values("day")
            .annotate(count=Count("pk"), seconds=_total(field, since))
        )
        for row in rows:
            days[row["day"]].update({
                f"{name}_seconds": round(row["seconds"].total_seconds()), f"{name}_count": row["count"],
            })

    # What became of the orders that were placed on a day. Only this gives a fair success rate,
    # because an order of today may be delivered tomorrow.
    orders = Delivery.objects.filter(order__created_at__gte=first, order__created_at__lt=last)
    for row in orders.annotate(day=TruncDate("order__created_at")).order_by().values("day").annotate(
        total=Count("pk"), delivered=Count("pk", filter=Q(status=DeliveryStatus.DELIVERED)),
        closed=Count("pk", filter=~Q(status__in=OPEN_STATUSES)),
    ):
        days[row["day"]].update(
            cohort_orders=row["total"], cohort_delivered=row["delivered"], cohort_closed=row["closed"],
        )

    jobs = DispatchJob.objects.filter(created_at__gte=first, created_at__lt=last).annotate(
        was_escalated=Q(status=DispatchJob.Status.ESCALATED)
        | Exists(DispatchIntervention.objects.filter(dispatch_job=OuterRef("pk"))),
    )
    for row in jobs.annotate(day=TruncDate("created_at")).order_by().values("day").annotate(
        total=Count("pk"), assigned=Count("pk", filter=Q(status=DispatchJob.Status.ASSIGNED)),
        attempts=Sum("attempt_count"), searched=Count("pk", filter=Q(attempt_count__gt=0)),
        escalated=Count("pk", filter=Q(was_escalated=True)),
    ):
        days[row["day"]].update(
            jobs=row["total"], jobs_assigned=row["assigned"], retries=row["attempts"] - row["searched"],
            escalations=row["escalated"],
        )

    statuses = dict(orders.order_by().values_list("status").annotate(Count("pk")))
    return {
        "start": start, "end": end,
        "days": [{"date": date, **numbers} for date, numbers in days.items()],
        "statuses": {status: statuses.get(status, 0) for status in DeliveryStatus.values},
        "pipeline": _pipeline(),
    }


def rider_performance(start, end, *, rider_id=None):
    """Deliveries and offer answers per rider. Pass a rider_id to get only that rider."""
    first, last = period(start, end)
    riders = RiderProfile.objects.filter(user__role=User.Role.RIDER, user__is_active=True).select_related("user")
    if rider_id is not None:
        riders = riders.filter(pk=rider_id)
    completed = {
        row["assigned_rider_id"]: row
        for row in Delivery.objects.filter(delivered_at__gte=first, delivered_at__lt=last).order_by()
        .values("assigned_rider_id").annotate(count=Count("pk"), seconds=_total("delivered_at", "assigned_at"))
    }
    offers = {}
    for rider, status, count in (
        DeliveryOffer.objects.filter(offered_at__gte=first, offered_at__lt=last).order_by()
        .values_list("reservation__rider_id", "status").annotate(Count("pk"))
    ):
        offers.setdefault(rider, {})[status] = count

    return [
        {
            "rider_id": rider.pk,
            "name": rider.user.username,
            "vehicle_type": rider.vehicle_type,
            "is_online": rider.is_online,
            "availability_status": rider.availability_status,
            "completed": completed[rider.pk]["count"] if rider.pk in completed else 0,
            "delivery_seconds": round(completed[rider.pk]["seconds"].total_seconds()) if rider.pk in completed else 0,
            "offers": {
                status.lower(): offers.get(rider.pk, {}).get(status, 0) for status in DeliveryOffer.Status.values
            },
        }
        for rider in riders.order_by("user__username")
    ]


def rider_days(start, end, rider_id):
    """Completed deliveries of one rider per day."""
    first, last = period(start, end)
    counts = dict(
        Delivery.objects.filter(assigned_rider_id=rider_id, delivered_at__gte=first, delivered_at__lt=last)
        .annotate(day=TruncDate("delivered_at")).order_by().values_list("day").annotate(Count("pk"))
    )
    dates = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return [{"date": date, "completed": counts.get(date, 0)} for date in dates]


def order_activity(start, end):
    """When orders come in: one entry per weekday (Monday is 1) and local hour that has any."""
    first, last = period(start, end)
    rows = (
        Delivery.objects.filter(order__created_at__gte=first, order__created_at__lt=last)
        .annotate(weekday=ExtractIsoWeekDay("order__created_at"), hour=ExtractHour("order__created_at"))
        .order_by("weekday", "hour").values("weekday", "hour").annotate(orders=Count("pk"))
    )
    return list(rows)


def _pipeline():
    """How far the analytics consumer is behind, so that a page can say when its totals are incomplete."""
    group = CONSUMER_GROUPS[ANALYTICS_GROUP]
    processed = ProcessedEvent.objects.filter(consumer_group=ANALYTICS_GROUP)
    waiting = OutboxEvent.objects.filter(event_type__in=list(group.handlers)).exclude(
        Exists(processed.filter(event_id=OuterRef("event_id")))
    )
    return {
        "pending_events": waiting.count(),
        "last_processed_at": processed.aggregate(latest=Max("processed_at"))["latest"],
    }


def _time_of(deliveries, until, since):
    result = deliveries.aggregate(count=Count("pk"), seconds=_total(until, since))
    return {"count": result["count"], "seconds": round(result["seconds"].total_seconds()) if result["seconds"] else 0}


def _total(until, since):
    return Sum(ExpressionWrapper(F(until) - F(since), output_field=DurationField()))
