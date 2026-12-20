from django.conf import settings
from django.db import models
from django.utils import timezone

from .event_types import AggregateType, EventType


class OutboxEvent(models.Model):
    """An event that waits in PostgreSQL until a publisher worker sends it to Kafka."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        RETRY_SCHEDULED = "RETRY_SCHEDULED", "Retry scheduled"
        PUBLISHED = "PUBLISHED", "Published"
        FAILED = "FAILED", "Failed"

    event_id = models.UUIDField(unique=True, editable=False)
    event_type = models.CharField(max_length=50, choices=EventType.choices)
    event_version = models.PositiveSmallIntegerField()
    aggregate_type = models.CharField(max_length=20, choices=AggregateType.choices)
    aggregate_id = models.CharField(max_length=64)
    topic = models.CharField(max_length=249)
    message_key = models.CharField(max_length=64)
    # The complete message from DomainEvent.to_dict(), so the publisher never rebuilds it.
    payload = models.JSONField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    # Publisher workers use these to claim, retry and report failures. A new event is due at once.
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(default=timezone.now)
    claim_token = models.UUIDField(null=True, blank=True, editable=False)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        # Oldest first: events must leave in the order they were saved.
        ordering = ("id",)
        indexes = [
            # Both skip published events, so claiming stays fast while the table grows.
            models.Index(
                fields=("id",),
                condition=~models.Q(status="PUBLISHED"),
                name="outbox_event_unresolved_idx",
            ),
            models.Index(
                fields=("topic", "message_key", "id"),
                condition=~models.Q(status="PUBLISHED"),
                name="outbox_event_key_order_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=(
                    "PENDING", "PROCESSING", "RETRY_SCHEDULED", "PUBLISHED", "FAILED",
                )),
                name="outbox_event_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="PUBLISHED", published_at__isnull=False)
                    | (~models.Q(status="PUBLISHED") & models.Q(published_at__isnull=True))
                ),
                name="outbox_event_published_matches",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="PROCESSING", claim_token__isnull=False, lease_expires_at__isnull=False)
                    | (
                        ~models.Q(status="PROCESSING")
                        & models.Q(claim_token__isnull=True, lease_expires_at__isnull=True)
                    )
                ),
                name="outbox_event_claim_matches",
            ),
        ]

    def __str__(self):
        return f"Outbox event #{self.pk} {self.event_type} ({self.status})"


class OutboxIntervention(models.Model):
    """Records which administrator gave a failed event new attempts, and why."""

    event = models.ForeignKey(OutboxEvent, on_delete=models.PROTECT, related_name="interventions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="outbox_interventions")
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.CheckConstraint(condition=~models.Q(reason=""), name="outbox_intervention_reason"),
        ]

    def __str__(self):
        return f"Outbox intervention #{self.pk}"


class ProcessedEvent(models.Model):
    """Proof that one consumer group has already applied one event.

    Kafka can deliver an event more than once, at the same or at another offset.
    Only the event_id stays the same, so that is what identifies a repeat.
    """

    consumer_group = models.CharField(max_length=100)
    event_id = models.UUIDField()
    # Where the group first handled the event. For tracing only.
    topic = models.CharField(max_length=249)
    partition = models.PositiveIntegerField()
    offset = models.PositiveBigIntegerField()
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # Per group, because every group has its own work to do for the same event.
            models.UniqueConstraint(
                fields=("consumer_group", "event_id"), name="unique_processed_event_per_group",
            ),
        ]

    def __str__(self):
        return f"{self.event_id} in {self.consumer_group}"


class ConsumerFailure(models.Model):
    """A message that a consumer group could not handle, with everything needed to try it again."""

    class Status(models.TextChoices):
        RETRYING = "RETRYING", "Retrying"
        RECOVERED = "RECOVERED", "Recovered"
        DEAD_LETTERED = "DEAD_LETTERED", "Dead lettered"
        REPLAYED = "REPLAYED", "Replayed"

    consumer_group = models.CharField(max_length=100)
    topic = models.CharField(max_length=249)
    partition = models.PositiveIntegerField()
    offset = models.PositiveBigIntegerField()
    message_key = models.TextField(blank=True)
    # Exactly what Kafka delivered, because it may not even be a valid event.
    message = models.TextField(blank=True)
    event_id = models.UUIDField(null=True, blank=True)
    event_type = models.CharField(max_length=50, blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RETRYING)
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(default=timezone.now)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    replayed_at = models.DateTimeField(null=True, blank=True)
    replayed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="replayed_failures",
    )
    replay_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-updated_at", "-pk")
        constraints = [
            # One row per message and group, so attempts survive a restart of the consumer.
            models.UniqueConstraint(
                fields=("consumer_group", "topic", "partition", "offset"), name="unique_failure_per_message",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=("RETRYING", "RECOVERED", "DEAD_LETTERED", "REPLAYED")),
                name="consumer_failure_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="REPLAYED", replayed_at__isnull=False, replayed_by__isnull=False)
                    & ~models.Q(replay_reason="")
                ) | (
                    ~models.Q(status="REPLAYED")
                    & models.Q(replayed_at__isnull=True, replayed_by__isnull=True, replay_reason="")
                ),
                name="consumer_failure_replay_matches",
            ),
        ]

    def __str__(self):
        return self.failure_id

    @property
    def failure_id(self):
        """The same failure always has the same ID, even if it reaches the DLQ twice."""
        return f"{self.consumer_group}/{self.topic}/{self.partition}/{self.offset}"
