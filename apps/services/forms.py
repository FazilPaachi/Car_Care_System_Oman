from django import forms

from apps.core.forms import INPUT_CLASS, TEXTAREA_CLASS

from .models import Service


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = (
            "name",
            "description",
            "estimated_duration",
            "base_price",
        )

        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. Periodic Oil Change",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": TEXTAREA_CLASS,
                    "rows": 3,
                    "placeholder": "What this service includes (optional)",
                }
            ),
            "estimated_duration": forms.NumberInput(
                attrs={
                    "class": INPUT_CLASS,
                    "min": 1,
                    "placeholder": "30",
                }
            ),
            "base_price": forms.NumberInput(
                attrs={
                    "class": INPUT_CLASS,
                    "min": "0",
                    "step": "0.01",
                    "placeholder": "0.00",
                }
            ),
        }