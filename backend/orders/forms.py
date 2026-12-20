from decimal import Decimal

from django import forms

from .models import Delivery


class OrderForm(forms.Form):
    pickup_address = forms.CharField(max_length=255)
    pickup_latitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=Decimal("-90"), max_value=Decimal("90"),
    )
    pickup_longitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=Decimal("-180"), max_value=Decimal("180"),
    )
    dropoff_address = forms.CharField(max_length=255)
    dropoff_latitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=Decimal("-90"), max_value=Decimal("90"),
    )
    dropoff_longitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=Decimal("-180"), max_value=Decimal("180"),
    )
    description = forms.CharField(max_length=2000, required=False)
    delivery_instructions = forms.CharField(max_length=2000, required=False)


class OrderFilterForm(forms.Form):
    status = forms.ChoiceField(choices=Delivery.Status.choices, required=False)
    group = forms.ChoiceField(choices=(("active", "Active"), ("finished", "Finished")), required=False)
    search = forms.CharField(max_length=100, required=False)
