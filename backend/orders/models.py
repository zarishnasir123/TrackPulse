from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.contrib.postgres.functions import RandomUUID
from django.db import models
from django.utils import timezone

from .lifecycle import ACTIVE_DELIVERY_STATUSES, DeliveryStatus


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
    Status = DeliveryStatus

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="delivery")
    assigned_rider = models.ForeignKey(
        "accounts.RiderProfile",
        on_delete=models.PROTECT,
        related_name="assigned_deliveries",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLACED, db_index=True, editable=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    assigned_at = models.DateTimeField(blank=True, null=True)
    picked_up_at = models.DateTimeField(blank=True, null=True)
    delivered_at = models.DateTimeField(blank=True, null=True)
    cancelled_at = models.DateTimeField(blank=True, null=True)
    returned_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=tuple(DeliveryStatus.values)),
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
            models.CheckConstraint(
                condition=(
                    models.Q(status="RETURNED", returned_at__isnull=False)
                    | (~models.Q(status="RETURNED") & models.Q(returned_at__isnull=True))
                ),
                name="delivery_returned_timestamp",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status__in=("DELIVERY_EXCEPTION", "RETURN_REQUIRED", "RETURNING", "RETURNED"))
                    | models.Q(assigned_rider__isnull=False, assigned_at__isnull=False)
                ),
                name="delivery_exception_requires_rider",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status__in=("RETURN_REQUIRED", "RETURNING", "RETURNED"))
                    | models.Q(picked_up_at__isnull=False)
                ),
                name="delivery_return_requires_pickup",
            ),
        ]


class DeliveryHistorySource(models.TextChoices):
    RIDER = "RIDER", "Rider"
    CUSTOMER = "CUSTOMER", "Customer"
    DISPATCHER = "DISPATCHER", "Dispatcher"
    SYSTEM = "SYSTEM", "System"


class DeliveryStatusHistory(models.Model):
    Source = DeliveryHistorySource

    event_id = models.UUIDField(db_default=RandomUUID(), unique=True, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="status_history")
    previous_status = models.CharField(max_length=20, choices=Delivery.Status.choices, blank=True, null=True)
    new_status = models.CharField(max_length=20, choices=Delivery.Status.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="delivery_status_changes",
        blank=True,
        null=True,
    )
    source = models.CharField(max_length=10, choices=Source.choices, blank=True, null=True)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [
            models.Index(fields=("delivery", "created_at", "id"), name="delivery_history_order_idx"),
            models.Index(fields=("created_at", "id"), name="delivery_history_time_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(source__isnull=True) | models.Q(source__in=DeliveryHistorySource.values),
                name="delivery_history_source_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(latitude__isnull=True, longitude__isnull=True)
                    | models.Q(
                        latitude__isnull=False, longitude__isnull=False,
                        latitude__range=(-90, 90), longitude__range=(-180, 180),
                    )
                ),
                name="delivery_history_location_valid",
            ),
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


class DeliveryVerification(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        VERIFIED = "VERIFIED", "Verified"
        EXPIRED = "EXPIRED", "Expired"
        LOCKED = "LOCKED", "Locked"
        REVOKED = "REVOKED", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="verifications")
    code_digest = models.CharField(max_length=64, editable=False)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField()
    last_failed_at = models.DateTimeField(blank=True, null=True)
    verified_at = models.DateTimeField(blank=True, null=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="verified_deliveries",
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        indexes = [
            models.Index(fields=("delivery", "created_at"), name="verification_issued_idx"),
            models.Index(fields=("delivery", "last_failed_at"), name="verification_failure_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("delivery",), condition=models.Q(status="PENDING"), name="one_pending_delivery_verification",
            ),
            models.UniqueConstraint(
                fields=("delivery",), condition=models.Q(status="VERIFIED"), name="one_verified_delivery_proof",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=("PENDING", "VERIFIED", "EXPIRED", "LOCKED", "REVOKED")),
                name="verification_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(max_attempts__gt=0, failed_attempts__lte=models.F("max_attempts")),
                name="verification_valid_attempts",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(failed_attempts=0, last_failed_at__isnull=True)
                    | models.Q(failed_attempts__gt=0, last_failed_at__isnull=False)
                ),
                name="verification_failure_timestamp",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")), name="verification_positive_lifetime",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="VERIFIED", verified_at__gte=models.F("created_at"),
                             verified_at__lt=models.F("expires_at"), verified_at__isnull=False)
                    | (~models.Q(status="VERIFIED") & models.Q(verified_at__isnull=True, verified_by__isnull=True))
                ),
                name="verification_verified_timestamp",
            ),
        ]



class DeliveryException(models.Model):
    class Reason(models.TextChoices):
        RIDER_BREAKDOWN = "RIDER_BREAKDOWN", "Rider breakdown"
        CUSTOMER_UNAVAILABLE = "CUSTOMER_UNAVAILABLE", "Customer unavailable"
        UNSAFE_LOCATION = "UNSAFE_LOCATION", "Unsafe location"
        DAMAGED_PARCEL = "DAMAGED_PARCEL", "Damaged parcel"
        OTHER = "OTHER", "Other"
        PICKUP_UNAVAILABLE = "PICKUP_UNAVAILABLE", "Pickup unavailable"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        RESOLVED = "RESOLVED", "Resolved"

    class Action(models.TextChoices):
        REDISPATCH = "REDISPATCH", "Redispatch"
        RESUME = "RESUME", "Resume"
        RETURN = "RETURN", "Authorize return"
        CANCEL = "CANCEL", "Cancelled by customer"

    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="exceptions")
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reported_delivery_exceptions",
    )
    reason_code = models.CharField(max_length=24, choices=Reason.choices)
    description = models.CharField(max_length=500, blank=True)
    status_at_report = models.CharField(max_length=20, choices=Delivery.Status.choices)
    resolution_status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    resolution_action = models.CharField(max_length=10, choices=Action.choices, null=True, blank=True)
    resolution_reason = models.CharField(max_length=500, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="resolved_delivery_exceptions",
    )
    reported_at = models.DateTimeField(default=timezone.now, editable=False)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-reported_at", "-id")
        indexes = [
            models.Index(fields=("resolution_status", "-reported_at", "-id"), name="delivery_exception_queue_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("delivery",), condition=models.Q(resolution_status="OPEN"), name="delivery_one_open_exception",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        resolution_status="OPEN", resolution_action__isnull=True,
                        resolved_by__isnull=True, resolved_at__isnull=True, resolution_reason="",
                    )
                    | models.Q(
                        resolution_status="RESOLVED", resolution_action__in=("REDISPATCH", "RESUME", "RETURN", "CANCEL"),
                        resolution_action__isnull=False, resolved_by__isnull=False,
                        resolved_at__isnull=False, resolved_at__gte=models.F("reported_at"),
                    )
                ),
                name="delivery_exception_resolution_valid",
            ),
        ]


class DeliveryAssignmentHistory(models.Model):
    class EndReason(models.TextChoices):
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        REASSIGNED = "REASSIGNED", "Reassigned"
        RETURNED = "RETURNED", "Returned"

    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="assignment_history")
    rider = models.ForeignKey(
        "accounts.RiderProfile", on_delete=models.PROTECT, related_name="delivery_assignment_history",
    )
    dispatch_job = models.OneToOneField(
        "dispatch.DispatchJob", on_delete=models.SET_NULL, related_name="assignment", blank=True, null=True,
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="assigned_delivery_history",
    )
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(blank=True, null=True)
    end_reason = models.CharField(max_length=10, choices=EndReason.choices, blank=True)

    class Meta:
        ordering = ("assigned_at", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("delivery",), condition=models.Q(ended_at__isnull=True), name="delivery_one_open_assignment",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(ended_at__isnull=True, end_reason="")
                    | models.Q(
                        ended_at__isnull=False, ended_at__gte=models.F("assigned_at"),
                        end_reason__in=("COMPLETED", "CANCELLED", "REASSIGNED", "RETURNED"),
                    )
                ),
                name="delivery_assignment_end_valid",
            ),
        ]
