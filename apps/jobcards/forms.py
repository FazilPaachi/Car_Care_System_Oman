from django import forms
from django.db.models import Q

from apps.services.models import Service

from .choices import JobCardStatus, JobStatus, Priority
from .selectors import get_mechanics
from .services import blocked_removals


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


class JobCardEditForm(JobCardForm):
    """
    Edit an existing job card. Services already on the card stay selectable
    even if they have since been deactivated, and a service can't be unticked
    once work on it has started.
    """

    def __init__(self, *args, job_card, **kwargs):
        super().__init__(*args, **kwargs)
        self.job_card = job_card

        current_ids = [line.service_id for line in job_card.services.all()]

        self.fields["services"].queryset = Service.objects.filter(
            Q(is_active=True) | Q(pk__in=current_ids)
        )

        if not self.is_bound:
            self.initial.setdefault("services", current_ids)
            self.initial.setdefault("priority", job_card.priority)
            self.initial.setdefault("remarks", job_card.remarks)

    def clean_services(self):
        services = self.cleaned_data["services"]

        blocked = blocked_removals(self.job_card, services)
        if blocked:
            raise forms.ValidationError(
                "Work has already started on: "
                + ", ".join(blocked)
                + ". These services can't be removed."
            )

        return services


class AssignMechanicForm(forms.Form):
    technician = forms.ModelChoiceField(
        queryset=None,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = get_mechanics()


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=JobStatus.choices)

    note = forms.CharField(
        required=False,
        max_length=500,
    )
    

class JobCardFilterForm(forms.Form):
    """Search / status / date range filters on the job card list (GET)."""

    search = forms.CharField(required=False)

    status = forms.ChoiceField(
        required=False,
        choices=[("", "All")] + JobCardStatus.choices,
    )

    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )

    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )

    def clean(self):
        cleaned = super().clean()

        date_from = cleaned.get("date_from")
        date_to = cleaned.get("date_to")

        if date_from and date_to and date_from > date_to:
            raise forms.ValidationError(
                "The 'From' date must be on or before the 'To' date."
            )

        return cleaned