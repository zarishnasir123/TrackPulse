from django.db import migrations
from django.db.models import F, Q


def backfill_existing_sources(apps, schema_editor):
    history = apps.get_model("orders", "DeliveryStatusHistory").objects.using(schema_editor.connection.alias)
    unidentified = history.filter(actor_id__isnull=False, source__isnull=True)

    unidentified.filter(actor_id=F("delivery__order__customer_id")).filter(
        Q(previous_status__isnull=True, new_status="PLACED")
        | Q(previous_status="PLACED", new_status="CANCELLED"),
    ).update(source="CUSTOMER")
    unidentified.filter(
        previous_status="PLACED",
        new_status="ASSIGNED",
        actor_id=F("delivery__assigned_rider__user_id"),
    ).update(source="RIDER")


class Migration(migrations.Migration):
    dependencies = [("orders", "0004_delivery_history_audit_fields")]

    operations = [migrations.RunPython(backfill_existing_sources, migrations.RunPython.noop)]
