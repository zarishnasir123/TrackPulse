from django import forms
from django.contrib.auth.forms import BaseUserCreationForm

from .models import User


class NormalizedEmailField(forms.EmailField):
    def clean(self, value):
        return super().clean(value).lower()


class CustomerRegistrationForm(BaseUserCreationForm):
    email = NormalizedEmailField(max_length=254)

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.for_login_email(email).exists():
            raise forms.ValidationError("A user with that email already exists.", code="unique")
        return email

    class Meta(BaseUserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class LoginForm(forms.Form):
    email = NormalizedEmailField(max_length=254)
    password = forms.CharField(strip=False)


class ChangePasswordForm(forms.Form):
    current_password = forms.CharField(strip=False)
    new_password = forms.CharField(strip=False)
    new_password_confirmation = forms.CharField(strip=False)

    def clean_new_password_confirmation(self):
        confirmation = self.cleaned_data["new_password_confirmation"]
        new_password = self.cleaned_data.get("new_password")
        if new_password is not None and new_password != confirmation:
            raise forms.ValidationError("The new passwords do not match.")
        return confirmation


def validate_json_form(form_class, data):
    form = form_class(data)
    errors = {
        field: ["Unexpected field."]
        for field in sorted(data.keys() - form.fields.keys())
    }
    errors.update({
        field: ["Expected a string."]
        for field in form.fields.keys() & data.keys()
        if not isinstance(data[field], str)
    })
    if errors:
        return None, errors
    if form.is_valid():
        return form, None
    return None, {
        field: [item["message"] for item in messages]
        for field, messages in form.errors.get_json_data().items()
    }
