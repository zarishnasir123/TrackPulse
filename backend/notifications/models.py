from django.conf import settings
from django.db import models


class Notification(models.Model):
    """An in-app message for one user, created by the notification consumer."""

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    order = models.ForeignKey("orders.Order", on_delete=models.CASCADE, related_name="notifications")
    event_id = models.UUIDField(editable=False)
    event_type = models.CharField(max_length=50)
    title = models.CharField(max_length=120)
    message = models.CharField(max_length=300)
    # When the business event happened. The consumer may have been behind.
    occurred_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-occurred_at", "-pk")
        indexes = [
            models.Index(fields=("recipient", "-occurred_at", "-id"), name="notification_recent_idx"),
            # Every page shows the number of unread notifications, so counting them must stay cheap.
            models.Index(
                fields=("recipient",), condition=models.Q(read_at__isnull=True), name="notification_unread_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(fields=("recipient", "event_id"), name="unique_notification_per_event"),
        ]

    def __str__(self):
        return f"{self.title} for {self.recipient_id}"
