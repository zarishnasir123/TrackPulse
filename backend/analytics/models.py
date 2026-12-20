from django.db import models


class DailyAnalytics(models.Model):
    """Business totals for one local calendar day, counted by the analytics consumer."""

    date = models.DateField(unique=True)
    total_orders = models.PositiveIntegerField(default=0)
    cancelled_orders = models.PositiveIntegerField(default=0)
    # Counts assignments, so a delivery that is given to a second rider counts twice.
    assigned_deliveries = models.PositiveIntegerField(default=0)
    completed_deliveries = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("-date",)
        verbose_name_plural = "daily analytics"

    def __str__(self):
        return f"Analytics for {self.date}"
