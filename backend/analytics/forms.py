from datetime import timedelta

from django import forms
from django.utils import timezone

LONGEST_PERIOD_DAYS = 366


class PeriodForm(forms.Form):
    """Two local calendar days, both included. Without them: the last 30 days."""

    start = forms.DateField(required=False)
    end = forms.DateField(required=False)

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        end = data["end"] or timezone.localdate()
        start = data["start"] or end - timedelta(days=29)
        if start > end:
            self.add_error("start", "The period must start before it ends.")
        elif (end - start).days >= LONGEST_PERIOD_DAYS:
            self.add_error("start", f"Choose at most {LONGEST_PERIOD_DAYS} days.")
        return {"start": start, "end": end}
