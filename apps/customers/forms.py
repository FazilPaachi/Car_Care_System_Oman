from django import forms

from apps.core.constants import normalize_phone
from apps.core.forms import INPUT_CLASS, TEXTAREA_CLASS

from .models import Customer, phone_validator


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = (
            "full_name",
            "phone_number",
            "email",
            "address",
        )

        widgets = {
            "full_name": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. Rahul Nair",
                    "autocomplete": "name",
                }
            ),
            "phone_number": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. +919876543210 or 9876543210",
                    "autocomplete": "tel",
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "name@example.com (optional)",
                    "autocomplete": "email",
                }
            ),
            "address": forms.Textarea(
                attrs={
                    "class": TEXTAREA_CLASS,
                    "rows": 3,
                    "placeholder": "Street, city, landmark (optional)",
                    "autocomplete": "street-address",
                }
            ),
        }

    def clean_phone_number(self):
        phone = normalize_phone(self.cleaned_data["phone_number"])
        phone_validator(phone)
        return phone