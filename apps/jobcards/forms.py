from django import forms

from apps.services.models import Service

from .choices import Priority


class ServiceChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} ({obj.estimated_duration} min)"


class JobCardForm(forms.Form):
    services = ServiceChoiceField(
        queryset=Service.objects.none(),
        widget=forms.CheckboxSelectMultiple(
            attrs={"class": "form-check-input"},
        ),
        error_messages={"required": "Select at least one service."},
    )

    priority = forms.ChoiceField(
        choices=Priority.choices,
        initial=Priority.NORMAL,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    remarks = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Customer complaints, notes for the workshop (optional)",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = Service.objects.filter(is_active=True)