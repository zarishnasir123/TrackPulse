from django.db import models
from django.utils import timezone

from .event_types import AggregateType, EventType


class OutboxEvent(models.Model):
    """An event that waits in PostgreSQL until the publisher worker sends it to Kafka."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PUBLISHED = "PUBLISHED", "Published"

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

    # The publisher worker uses these to claim, retry and report failures. A new event is due at once.
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(default=timezone.now)
    claim_token = models.UUIDField(null=True, blank=True, editable=False)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        # Oldest first: events must leave in the order they were saved.
        ordering = ("id",)
        indexes = [
            models.Index(
                fields=("next_retry_at", "id"),
                condition=models.Q(status="PENDING"),
                name="outbox_event_due_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=("PENDING", "PUBLISHED")),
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
                    models.Q(claim_token__isnull=True, lease_expires_at__isnull=True)
                    | models.Q(claim_token__isnull=False, lease_expires_at__isnull=False)
                ),
                name="outbox_event_claim_matches",
            ),
        ]

    def __str__(self):
        return f"Outbox event #{self.pk} {self.event_type} ({self.status})"
