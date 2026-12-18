from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


class DispatchJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SEARCHING = "SEARCHING", "Searching"
        CANDIDATE_READY = "CANDIDATE_READY", "Candidate ready"
        WAITING_FOR_RESPONSE = "WAITING_FOR_RESPONSE", "Waiting for response"
        RETRY_SCHEDULED = "RETRY_SCHEDULED", "Retry scheduled"
        ASSIGNED = "ASSIGNED", "Assigned"
        ESCALATED = "ESCALATED", "Escalated"
        CANCELLED = "CANCELLED", "Cancelled"

    class Mode(models.TextChoices):
        AUTOMATIC = "AUTOMATIC", "Automatic"
        MANUAL = "MANUAL", "Manual"

    FINAL_STATUSES = (Status.ASSIGNED, Status.CANCELLED)

    delivery = models.ForeignKey("orders.Delivery", on_delete=models.CASCADE, related_name="dispatch_jobs")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    mode = models.CharField(max_length=9, choices=Mode.choices, default=Mode.AUTOMATIC)
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField()
    claim_token = models.UUIDField(null=True, blank=True, editable=False)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(fields=("status", "-created_at", "-id"), name="dispatch_job_status_recent_idx"),
            models.Index(
                fields=("next_retry_at", "id"),
                condition=models.Q(status__in=("PENDING", "RETRY_SCHEDULED")),
                name="dispatch_job_due_idx",
            ),
            models.Index(
                fields=("lease_expires_at", "id"),
                condition=models.Q(status="SEARCHING"),
                name="dispatch_job_lease_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("delivery",),
                condition=~models.Q(status__in=("ASSIGNED", "CANCELLED")),
                name="dispatch_one_open_job_per_delivery",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=(
                    "PENDING", "SEARCHING", "CANDIDATE_READY", "WAITING_FOR_RESPONSE",
                    "RETRY_SCHEDULED", "ASSIGNED", "ESCALATED", "CANCELLED",
                )),
                name="dispatch_job_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(mode__in=("AUTOMATIC", "MANUAL")),
                name="dispatch_job_mode_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="SEARCHING", claim_token__isnull=False, lease_expires_at__isnull=False)
                    | (~models.Q(status="SEARCHING") & models.Q(claim_token__isnull=True, lease_expires_at__isnull=True))
                ),
                name="dispatch_job_claim_matches",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=("PENDING", "RETRY_SCHEDULED"),
                        next_retry_at__isnull=False,
                        next_retry_at__lte=models.F("deadline_at"),
                    )
                    | (
                        ~models.Q(status__in=("PENDING", "RETRY_SCHEDULED"))
                        & models.Q(next_retry_at__isnull=True)
                    )
                ),
                name="dispatch_job_schedule_matches",
            ),
        ]

    def __str__(self):
        return f"Dispatch job #{self.pk} ({self.status})"


class DispatchAttempt(models.Model):
    class Outcome(models.TextChoices):
        RUNNING = "RUNNING", "Running"
        CANDIDATE_READY = "CANDIDATE_READY", "Candidate ready"
        NO_CANDIDATES = "NO_CANDIDATES", "No candidates"
        ROUTING_UNAVAILABLE = "ROUTING_UNAVAILABLE", "Routing unavailable"
        OUTSIDE_SERVICE_AREA = "OUTSIDE_SERVICE_AREA", "Outside service area"
        LEASE_EXPIRED = "LEASE_EXPIRED", "Lease expired"
        DEADLINE_REACHED = "DEADLINE_REACHED", "Deadline reached"
        CANCELLED = "CANCELLED", "Cancelled"
        ERROR = "ERROR", "Unexpected error"

    dispatch_job = models.ForeignKey(DispatchJob, on_delete=models.CASCADE, related_name="attempts")
    attempt_number = models.PositiveIntegerField()
    search_radius_km = models.DecimalField(max_digits=15, decimal_places=6, null=True, blank=True)
    candidates_found = models.PositiveIntegerField(default=0)
    search_history = models.JSONField(default=list, blank=True)
    selected_rider = models.ForeignKey(
        "accounts.RiderProfile",
        on_delete=models.PROTECT,
        related_name="selected_dispatch_attempts",
        null=True,
        blank=True,
    )
    estimated_pickup_seconds = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=20, choices=Outcome.choices, default=Outcome.RUNNING)
    failure_reason = models.CharField(max_length=255, blank=True)
    started_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("attempt_number",)
        constraints = [
            models.UniqueConstraint(fields=("dispatch_job", "attempt_number"), name="dispatch_attempt_number_uniq"),
            models.UniqueConstraint(
                fields=("dispatch_job",),
                condition=models.Q(outcome="RUNNING"),
                name="dispatch_attempt_running_uniq",
            ),
            models.CheckConstraint(condition=models.Q(attempt_number__gt=0), name="dispatch_attempt_number_valid"),
            models.CheckConstraint(
                condition=models.Q(outcome__in=(
                    "RUNNING", "CANDIDATE_READY", "NO_CANDIDATES", "ROUTING_UNAVAILABLE",
                    "OUTSIDE_SERVICE_AREA", "LEASE_EXPIRED", "DEADLINE_REACHED", "CANCELLED", "ERROR",
                )),
                name="dispatch_attempt_outcome_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(outcome="RUNNING", completed_at__isnull=True)
                    | (
                        ~models.Q(outcome="RUNNING")
                        & models.Q(completed_at__isnull=False, completed_at__gte=models.F("started_at"))
                    )
                ),
                name="dispatch_attempt_completion",
            ),
            models.CheckConstraint(
                condition=models.Q(search_radius_km__isnull=True) | models.Q(search_radius_km__gt=0),
                name="dispatch_attempt_radius_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        outcome="CANDIDATE_READY",
                        selected_rider__isnull=False,
                        search_radius_km__isnull=False,
                        candidates_found__gt=0,
                    )
                    | (~models.Q(outcome="CANDIDATE_READY") & models.Q(selected_rider__isnull=True))
                ),
                name="dispatch_attempt_selection",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(estimated_pickup_seconds__isnull=True)
                    | models.Q(outcome="CANDIDATE_READY", selected_rider__isnull=False)
                ),
                name="dispatch_attempt_candidate_eta",
            ),
        ]

    def __str__(self):
        return f"Dispatch job #{self.dispatch_job_id}, attempt {self.attempt_number}"


class DispatchIntervention(models.Model):
    class Action(models.TextChoices):
        RETRY_REQUESTED = "dispatch.retry_requested", "Dispatch retry requested"

    dispatch_job = models.ForeignKey(DispatchJob, on_delete=models.CASCADE, related_name="interventions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="dispatch_interventions")
    action = models.CharField(max_length=32, choices=Action.choices, default=Action.RETRY_REQUESTED)
    previous_status = models.CharField(
        max_length=20, choices=DispatchJob.Status.choices, default=DispatchJob.Status.ESCALATED
    )
    new_status = models.CharField(
        max_length=20, choices=DispatchJob.Status.choices, default=DispatchJob.Status.PENDING
    )
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(condition=~models.Q(reason=""), name="dispatch_intervention_reason"),
        ]

    def __str__(self):
        return f"Dispatch intervention #{self.pk}"


class RiderReservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CONSUMED = "CONSUMED", "Consumed"
        RELEASED = "RELEASED", "Released"
        EXPIRED = "EXPIRED", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    rider = models.ForeignKey("accounts.RiderProfile", on_delete=models.PROTECT, related_name="reservations")
    dispatch_job = models.ForeignKey(DispatchJob, on_delete=models.PROTECT, related_name="reservations")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    reserved_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    released_at = models.DateTimeField(null=True, blank=True)
    release_reason = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=("expires_at", "id"),
                condition=models.Q(status="ACTIVE"),
                name="reservation_active_expiry_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("rider",),
                condition=models.Q(status="ACTIVE"),
                name="unique_active_reservation_per_rider",
            ),
            models.UniqueConstraint(
                fields=("dispatch_job",),
                condition=models.Q(status="ACTIVE"),
                name="unique_active_reservation_per_job",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("reserved_at")),
                name="valid_reservation_expiry",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="ACTIVE", released_at__isnull=True)
                    | models.Q(
                        status="CONSUMED",
                        released_at__isnull=False,
                        released_at__gte=models.F("reserved_at"),
                        released_at__lt=models.F("expires_at"),
                    )
                    | models.Q(
                        status="RELEASED", released_at__isnull=False, released_at__gte=models.F("reserved_at")
                    )
                    | models.Q(status="EXPIRED", released_at__isnull=False, released_at__gte=models.F("expires_at"))
                ),
                name="reservation_release_matches_status",
            ),
        ]

    def __str__(self):
        return f"Rider reservation {self.pk} ({self.status})"


class DeliveryOffer(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    reservation = models.OneToOneField(RiderReservation, on_delete=models.PROTECT, related_name="offer")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.PENDING)
    pickup_distance_km = models.FloatField()
    estimated_duration_seconds = models.PositiveIntegerField()
    offered_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=("expires_at", "id"),
                condition=models.Q(status="PENDING"),
                name="offer_pending_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("offered_at")),
                name="valid_offer_expiry",
            ),
            models.CheckConstraint(
                condition=models.Q(pickup_distance_km__gte=0),
                name="offer_pickup_distance_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status__in=("PENDING", "EXPIRED", "CANCELLED"), responded_at__isnull=True)
                    | models.Q(
                        status__in=("ACCEPTED", "REJECTED"),
                        responded_at__isnull=False,
                        responded_at__gte=models.F("offered_at"),
                        responded_at__lt=models.F("expires_at"),
                    )
                ),
                name="offer_response_matches_status",
            ),
        ]

    def __str__(self):
        return f"Delivery offer {self.pk} ({self.status})"
