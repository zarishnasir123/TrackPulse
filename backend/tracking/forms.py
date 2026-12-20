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
    accuracy_meters = forms.FloatField(min_value=0, required=False)

    def clean_accuracy_meters(self):
        if isinstance(self.data.get("accuracy_meters"), bool):
            raise forms.ValidationError("Enter a number.", code="invalid")
        accuracy = self.cleaned_data["accuracy_meters"]
        if accuracy is not None and accuracy <= 0:
            raise forms.ValidationError("Enter an accuracy greater than zero.", code="invalid")
        return accuracy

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


class LocationEvidenceForm(RiderLocationForm):
    """For actions that depend on where the rider is. The GPS reading may be left out, but not sent in part."""

    def __init__(self, data, *args, **kwargs):
        super().__init__(data, *args, **kwargs)
        if not data.keys() & RiderLocationForm.base_fields.keys():
            for name in RiderLocationForm.base_fields:
                del self.fields[name]

    def clean(self):
        cleaned = super().clean()
        reading = {name: cleaned.pop(name) for name in RiderLocationForm.base_fields if name in cleaned}
        return {**cleaned, "reading": reading or None}


class AcceptDeliveryOfferForm(forms.Form):
    """Acceptance takes the offer ID from the URL."""


class RejectDeliveryOfferForm(forms.Form):
    reason = forms.CharField(max_length=255, required=False)
