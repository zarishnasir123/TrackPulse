from datetime import timezone

from django import forms
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive

from accounts.models import RiderProfile


class RiderProfileForm(forms.Form):
    vehicle_type = forms.ChoiceField(choices=RiderProfile.VehicleType.choices)


class RiderLocationForm(forms.Form):
    latitude = forms.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90)
    longitude = forms.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180)
    recorded_at = forms.CharField(max_length=50)

    def clean_recorded_at(self):
        try:
            value = parse_datetime(self.cleaned_data["recorded_at"])
            if value is not None and not is_naive(value):
                return value.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
        raise forms.ValidationError(
            "Send an ISO 8601 datetime with a UTC offset.",
            code="invalid_datetime",
        )


class AcceptDeliveryOfferForm(forms.Form):
    """Acceptance takes the offer ID from the URL."""


class RejectDeliveryOfferForm(forms.Form):
    reason = forms.CharField(max_length=255, required=False)
