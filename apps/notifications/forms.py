from django import forms

from apps.core.forms import INPUT_CLASS, SELECT_CLASS, TEXTAREA_CLASS

from .models import NotificationChannel, NotificationEvent


class SendNotificationForm(forms.Form):
    channel = forms.ChoiceField(
        choices=NotificationChannel.choices,
        initial=NotificationChannel.WHATSAPP,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )

    event = forms.ChoiceField(
        choices=NotificationEvent.choices,
        initial=NotificationEvent.READY_FOR_PICKUP,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )

    subject = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "placeholder": "Auto-generated for email if left blank",
            }
        ),
    )

    message = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": TEXTAREA_CLASS,
                "rows": 4,
                "placeholder": "Leave blank to use the smart template message",
            }
        ),
    )
