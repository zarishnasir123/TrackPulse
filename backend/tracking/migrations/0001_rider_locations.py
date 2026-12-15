import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [("accounts", "0004_rider_availability")]

    operations = [
        migrations.CreateModel(
            name="RiderLocation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("latitude", models.DecimalField(decimal_places=6, max_digits=9)),
                ("longitude", models.DecimalField(decimal_places=6, max_digits=9)),
                ("recorded_at", models.DateTimeField()),
                (
                    "rider",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="locations",
                        to="accounts.riderprofile",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("rider", "recorded_at"), name="rider_location_timestamp_unique"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(latitude__range=(-90, 90)),
                        name="rider_location_valid_latitude",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(longitude__range=(-180, 180)),
                        name="rider_location_valid_longitude",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="LatestRiderLocation",
            fields=[
                (
                    "rider",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="latest_location",
                        serialize=False,
                        to="accounts.riderprofile",
                    ),
                ),
                ("latitude", models.DecimalField(decimal_places=6, max_digits=9)),
                ("longitude", models.DecimalField(decimal_places=6, max_digits=9)),
                ("recorded_at", models.DateTimeField()),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(latitude__range=(-90, 90)),
                        name="latest_rider_location_valid_latitude",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(longitude__range=(-180, 180)),
                        name="latest_rider_location_valid_longitude",
                    ),
                ],
            },
        ),
    ]
