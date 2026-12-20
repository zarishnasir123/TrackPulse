from django.db import models

from orders.lifecycle import DeliveryStatus


class RiderLocation(models.Model):
    rider = models.ForeignKey(
        "accounts.RiderProfile", on_delete=models.CASCADE, related_name="locations"
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    recorded_at = models.DateTimeField()
    received_at = models.DateTimeField(blank=True, editable=False, null=True)
    accuracy_meters = models.FloatField(blank=True, null=True)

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
            models.CheckConstraint(
                condition=models.Q(accuracy_meters__isnull=True) | models.Q(
                    accuracy_meters__gt=0, accuracy_meters__lt=float("inf"),
                ),
                name="rider_location_valid_accuracy",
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
    received_at = models.DateTimeField(blank=True, editable=False, null=True)
    accuracy_meters = models.FloatField(blank=True, null=True)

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
            models.CheckConstraint(
                condition=models.Q(accuracy_meters__isnull=True) | models.Q(
                    accuracy_meters__gt=0, accuracy_meters__lt=float("inf"),
                ),
                name="latest_rider_location_valid_accuracy",
            ),
        ]


class DeliveryTracking(models.Model):
    """What a customer may see about an order, kept up to date by the tracking consumer.

    This is a copy for reading. The dispatch and delivery tables stay the source of truth.
    """

    order = models.OneToOneField(
        "orders.Order", on_delete=models.CASCADE, primary_key=True, related_name="tracking",
    )
    rider = models.ForeignKey(
        "accounts.RiderProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="tracked_orders",
    )
    status = models.CharField(max_length=20, choices=DeliveryStatus.choices)
    status_changed_at = models.DateTimeField()
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    location_recorded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-status_changed_at",)
        verbose_name_plural = "delivery tracking"

    def __str__(self):
        return f"Order #{self.order_id} ({self.status})"
