from django import forms
from .models import Booking, Devotee


class BookingForm(forms.ModelForm):

    class Meta:
        model = Booking
        fields = [
            "full_name",
            "gotra",
            "nakshatra",
            "rashi",
            "mobile",
            "email",
            "address",
            "package",
        ]

    def clean_mobile(self):
        mobile = self.cleaned_data["mobile"]

        mobile = mobile.strip()

        if not mobile.isdigit():
            raise forms.ValidationError(
                "Mobile number must contain only digits."
            )

        if len(mobile) < 10 or len(mobile) > 15:
            raise forms.ValidationError(
                "Enter a valid mobile number."
            )

        return mobile


class DevoteeForm(forms.ModelForm):

    class Meta:
        model = Devotee
        fields = [
            "full_name",
            "gotra",
            "nakshatra",
            "rashi",
        ]

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()

        if len(name) < 2:
            raise forms.ValidationError(
                "Please enter a valid name."
            )

        return name