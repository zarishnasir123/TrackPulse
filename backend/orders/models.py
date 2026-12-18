from decimal import Decimal

from django.conf import settings
from django.db import models


ACTIVE_DELIVERY_STATUSES = ("ASSIGNED", "PICKED_UP", "IN_TRANSIT")


class Order(models.Model):
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="delivery_orders"
    )
    pickup_address = models.CharField(max_length=255)
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    dropoff_address = models.CharField(max_length=255)
    dropoff_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    dropoff_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    description = models.TextField(max_length=2000, blank=True)
    delivery_instructions = models.TextField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("customer", "-created_at", "-id"), name="order_customer_recent_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    pickup_latitude__gte=Decimal("-90"), pickup_latitude__lte=Decimal("90"),
                    dropoff_latitude__gte=Decimal("-90"), dropoff_latitude__lte=Decimal("90"),
                ),
                name="order_latitudes_in_range",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    pickup_longitude__gte=Decimal("-180"), pickup_longitude__lte=Decimal("180"),
                    dropoff_longitude__gte=Decimal("-180"), dropoff_longitude__lte=Decimal("180"),
                ),
                name="order_longitudes_in_range",
            ),
        ]


class Delivery(models.Model):
    class Status(models.TextChoices):
        PLACED = "PLACED", "Placed"
        ASSIGNED = "ASSIGNED", "Assigned"
        PICKED_UP = "PICKED_UP", "Picked up"
        IN_TRANSIT = "IN_TRANSIT", "In transit"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="delivery")
    assigned_rider = models.ForeignKey(
        "accounts.RiderProfile",
        on_delete=models.PROTECT,
        related_name="assigned_deliveries",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLACED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    assigned_at = models.DateTimeField(blank=True, null=True)
    picked_up_at = models.DateTimeField(blank=True, null=True)
    delivered_at = models.DateTimeField(blank=True, null=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=(
                    "PLACED", "ASSIGNED", "PICKED_UP", "IN_TRANSIT", "DELIVERED", "CANCELLED",
                )),
                name="delivery_status_valid",
            ),
            models.UniqueConstraint(
                fields=("assigned_rider",),
                condition=models.Q(
                    status__in=ACTIVE_DELIVERY_STATUSES,
                    assigned_rider__isnull=False,
                ),
                name="unique_active_delivery_per_rider",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="CANCELLED", cancelled_at__isnull=False)
                    | (~models.Q(status="CANCELLED") & models.Q(cancelled_at__isnull=True))
                ),
                name="delivery_cancelled_timestamp",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="DELIVERED", delivered_at__isnull=False)
                    | (~models.Q(status="DELIVERED") & models.Q(delivered_at__isnull=True))
                ),
                name="delivery_delivered_timestamp",
            ),
        ]


class DeliveryStatusHistory(models.Model):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="status_history")
    previous_status = models.CharField(max_length=16, choices=Delivery.Status.choices, blank=True, null=True)
    new_status = models.CharField(max_length=16, choices=Delivery.Status.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="delivery_status_changes",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [
            models.Index(fields=("delivery", "created_at", "id"), name="delivery_history_order_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(new_status__in=Delivery.Status.values),
                name="delivery_history_new_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(previous_status__isnull=True, new_status=Delivery.Status.PLACED)
                    | (
                        models.Q(previous_status__in=Delivery.Status.values)
                        & models.Q(previous_status__isnull=False)
                        & ~models.Q(previous_status=models.F("new_status"))
                    )
                ),
                name="delivery_history_transition_valid",
            ),
            models.UniqueConstraint(
                fields=("delivery",),
                condition=models.Q(previous_status__isnull=True),
                name="delivery_one_initial_status",
            ),
        ]
