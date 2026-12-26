from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core.currency import (
    get_currency_symbol,
    get_default_tax_rate,
    get_tax_label,
    money_input_step,
)
from apps.core.forms import CHECKBOX_CLASS, INPUT_CLASS, SELECT_CLASS, TEXTAREA_CLASS

from .models import ItemCategory, ItemType, PaymentMethod


class InvoiceCreateForm(forms.Form):
    tax_rate = forms.DecimalField(
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0", "max": "100"}
        ),
    )

    discount_amount = forms.DecimalField(
        initial=Decimal("0.000"),
        min_value=Decimal("0.000"),
        decimal_places=3,
        required=False,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )

    tax_override_amount = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        required=False,
        widget=forms.NumberInput(
            attrs={
                "class": INPUT_CLASS,
                "min": "0",
                "placeholder": "Leave blank for exact calculation",
            }
        ),
    )

    tax_override_note = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "placeholder": "Reason for manual tax adjustment (required if overriding)",
            }
        ),
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": TEXTAREA_CLASS,
                "rows": 2,
                "placeholder": "Payment terms or invoice notes (optional)",
            }
        ),
    )

    def __init__(self, *args, show_override=False, **kwargs):
        super().__init__(*args, **kwargs)
        symbol = get_currency_symbol()
        tax_label = get_tax_label()
        step = money_input_step()

        self.fields["tax_rate"].label = f"{tax_label} Rate (%)"
        self.fields["tax_rate"].initial = get_default_tax_rate()
        self.fields["discount_amount"].label = f"Discount ({symbol})"
        self.fields["discount_amount"].widget.attrs["step"] = step
        self.fields["tax_override_amount"].label = f"Manual {tax_label} Override ({symbol})"
        self.fields["tax_override_amount"].widget.attrs["step"] = step
        self.fields["tax_override_note"].label = f"{tax_label} Override Reason"

        if not show_override:
            self.fields.pop("tax_override_amount", None)
            self.fields.pop("tax_override_note", None)

    def clean_discount_amount(self):
        return self.cleaned_data["discount_amount"] or Decimal("0.000")

    def clean(self):
        cleaned = super().clean()
        override_val = cleaned.get("tax_override_amount")
        override_note = (cleaned.get("tax_override_note") or "").strip()
        if override_val is not None and not override_note:
            self.add_error(
                "tax_override_note",
                "Please add a brief reason when overriding the calculated tax.",
            )
        return cleaned


class InvoiceItemForm(forms.Form):
    item_type = forms.ChoiceField(
        choices=ItemType.choices,
        initial=ItemType.PART,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )

    item_category = forms.ChoiceField(
        choices=ItemCategory.choices,
        initial=ItemCategory.GENERAL,
        required=False,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )

    description = forms.CharField(
        max_length=200,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS,
                "placeholder": "e.g. Synthetic Engine Oil 5W-30 (4L)",
            }
        ),
    )

    quantity = forms.DecimalField(
        initial=Decimal("1.000"),
        min_value=Decimal("0.001"),
        decimal_places=3,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.001", "min": "0.001"}
        ),
    )

    unit_price = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit_price"].widget.attrs["step"] = money_input_step()


class RecordPaymentForm(forms.Form):
    amount = forms.DecimalField(
        min_value=Decimal("0.001"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0.001"}),
    )

    payment_method = forms.ChoiceField(
        choices=PaymentMethod.choices,
        initial=PaymentMethod.CASH,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )

    payment_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
    )

    reference = forms.CharField(
        required=False,
        max_length=60,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "Card slip / NBO ref (optional)"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        step = money_input_step()
        self.fields["amount"].label = f"Amount ({get_currency_symbol()})"
        self.fields["amount"].widget.attrs["step"] = step
