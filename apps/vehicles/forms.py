from django import forms

from apps.core.constants import normalize_registration
from apps.core.forms import INPUT_CLASS, SELECT_CLASS

from .models import Vehicle


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        exclude = (
            "id",
            "customer",
            "created_at",
            "updated_at",
            "is_active",
        )

        widgets = {
            "registration_number": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "31468 or KL09AB1234",
                    "autocomplete": "off",
                }
            ),
            "plate_code": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. A, BB (optional)",
                    "autocomplete": "off",
                }
            ),
            "make": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Toyota"}
            ),
            "model": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Corolla (optional)"}
            ),
            "variant": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "VX (optional)"}
            ),
            "manufacture_year": forms.NumberInput(
                attrs={"class": INPUT_CLASS, "placeholder": "2022"}
            ),
            "category": forms.Select(attrs={"class": SELECT_CLASS}),
            "fuel_type": forms.Select(attrs={"class": SELECT_CLASS}),
            "transmission": forms.Select(attrs={"class": SELECT_CLASS}),
            "color": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Pearl White"}
            ),
            "odometer_reading": forms.NumberInput(
                attrs={"class": INPUT_CLASS, "placeholder": "45000"}
            ),
            "engine_number": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Optional"}
            ),
            "chassis_number": forms.TextInput(
                attrs={"class": INPUT_CLASS, "placeholder": "Optional"}
            ),
        }

    def clean_registration_number(self):
        return normalize_registration(self.cleaned_data["registration_number"])