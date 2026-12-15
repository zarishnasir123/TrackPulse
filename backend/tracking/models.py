from django.db import models


class RiderLocation(models.Model):
    rider = models.ForeignKey(
        "accounts.RiderProfile", on_delete=models.CASCADE, related_name="locations"
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    recorded_at = models.DateTimeField()

    class Meta:
        constraints = [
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
        ]


class LatestRiderLocation(models.Model):
    rider = models.OneToOneField(
        "accounts.RiderProfile",
        on_delete=models.CASCADE,
        related_name="latest_location",
        primary_key=True,
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    recorded_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(latitude__range=(-90, 90)),
                name="latest_rider_location_valid_latitude",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__range=(-180, 180)),
                name="latest_rider_location_valid_longitude",
            ),
        ]
