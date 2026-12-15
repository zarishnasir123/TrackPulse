from django.db import migrations, models
from django.utils import timezone


def backfill_rider_profiles(apps, schema_editor):
    user_model = apps.get_model("accounts", "User")
    rider_profile = apps.get_model("accounts", "RiderProfile")
    database = schema_editor.connection.alias
    rider_ids = (
        user_model.objects.using(database)
        .filter(role="RIDER", rider_profile__isnull=True)
        .values_list("pk", flat=True)
    )
    for user_id in rider_ids.iterator(chunk_size=500):
        rider_profile.objects.using(database).get_or_create(user_id=user_id)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_jwt_sessions")]

    operations = [
        migrations.AddField(
            model_name="riderprofile",
            name="availability_status",
            field=models.CharField(
                choices=[
                    ("AVAILABLE", "Available"),
                    ("RESERVED", "Reserved"),
                    ("BUSY", "Busy"),
                ],
                default="AVAILABLE",
                max_length=9,
            ),
        ),
        migrations.AddField(
            model_name="riderprofile",
            name="last_seen_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="riderprofile",
            name="created_at",
            field=models.DateTimeField(default=timezone.now, editable=False),
        ),
        migrations.AddField(
            model_name="riderprofile",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, default=timezone.now),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="riderprofile",
            constraint=models.CheckConstraint(
                condition=models.Q(availability_status__in=["AVAILABLE", "RESERVED", "BUSY"]),
                name="rider_availability_status_valid",
            ),
        ),
        migrations.RunPython(backfill_rider_profiles, migrations.RunPython.noop),
    ]
