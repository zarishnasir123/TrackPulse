from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracking", "0001_rider_locations")]

    operations = [
        migrations.AddField(
            model_name="riderlocation",
            name="accuracy_meters",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="riderlocation",
            name="received_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="latestriderlocation",
            name="accuracy_meters",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="latestriderlocation",
            name="received_at",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddConstraint(
            model_name="riderlocation",
            constraint=models.CheckConstraint(
                condition=models.Q(accuracy_meters__isnull=True) | models.Q(
                    accuracy_meters__gt=0, accuracy_meters__lt=float("inf"),
                ),
                name="rider_location_valid_accuracy",
            ),
        ),
        migrations.AddConstraint(
            model_name="latestriderlocation",
            constraint=models.CheckConstraint(
                condition=models.Q(accuracy_meters__isnull=True) | models.Q(
                    accuracy_meters__gt=0, accuracy_meters__lt=float("inf"),
                ),
                name="latest_rider_location_valid_accuracy",
            ),
        ),
    ]
