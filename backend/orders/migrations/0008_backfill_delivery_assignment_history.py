from django.db import migrations
from django.db.models import Exists, OuterRef, Subquery


def backfill_assignment_history(apps, schema_editor):
    database = schema_editor.connection.alias
    Delivery = apps.get_model("orders", "Delivery")
    Assignment = apps.get_model("orders", "DeliveryAssignmentHistory")
    DispatchJob = apps.get_model("dispatch", "DispatchJob")

    historical_job = DispatchJob.objects.using(database).filter(
        delivery_id=OuterRef("pk"), status="ASSIGNED",
    ).order_by("-pk").values("pk")[:1]
    deliveries = (
        Delivery.objects.using(database)
        .filter(assigned_rider__isnull=False, assigned_at__isnull=False)
        .filter(~Exists(Assignment.objects.using(database).filter(delivery_id=OuterRef("pk"))))
        .annotate(historical_job_id=Subquery(historical_job))
        .values_list("pk", "assigned_rider_id", "assigned_at", "status", "delivered_at",
                     "cancelled_at", "historical_job_id")
    )
    batch = []
    for delivery_id, rider_id, assigned_at, status, delivered_at, cancelled_at, job_id in deliveries.iterator():
        ended_at, end_reason = {
            "DELIVERED": (delivered_at, "COMPLETED"),
            "CANCELLED": (cancelled_at, "CANCELLED"),
        }.get(status, (None, ""))
        if ended_at is not None:
            ended_at = max(assigned_at, ended_at)
        batch.append(Assignment(
            delivery_id=delivery_id, rider_id=rider_id, dispatch_job_id=job_id,
            assigned_at=assigned_at, ended_at=ended_at, end_reason=end_reason,
        ))
        if len(batch) == 500:
            Assignment.objects.using(database).bulk_create(batch)
            batch.clear()
    if batch:
        Assignment.objects.using(database).bulk_create(batch)


class Migration(migrations.Migration):
    dependencies = [("orders", "0007_deliveryassignmenthistory_deliveryexception_and_more")]

    operations = [migrations.RunPython(backfill_assignment_history, migrations.RunPython.noop)]
