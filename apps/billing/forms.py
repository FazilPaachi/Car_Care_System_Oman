from decimal import Decimal

from django import forms

from apps.core.forms import INPUT_CLASS, SELECT_CLASS, TEXTAREA_CLASS

from .models import ItemType, PaymentMethod


class InvoiceCreateForm(forms.Form):
    tax_rate = forms.DecimalField(
        label="GST Rate (%)",
        initial=Decimal("18.00"),
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0", "max": "100"}
        ),
    )

    discount_amount = forms.DecimalField(
        label="Discount (₹)",
        initial=Decimal("0.00"),
        min_value=Decimal("0.00"),
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0"}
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

    def clean_discount_amount(self):
        return self.cleaned_data["discount_amount"] or Decimal("0.00")


class InvoiceItemForm(forms.Form):
    item_type = forms.ChoiceField(
        choices=ItemType.choices,
        initial=ItemType.PART,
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
        initial=Decimal("1.00"),
        min_value=Decimal("0.01"),
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0.01"}
        ),
    )

    unit_price = forms.DecimalField(
        min_value=Decimal("0.00"),
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0"}
        ),
    )


class RecordPaymentForm(forms.Form):
    amount = forms.DecimalField(
        label="Amount (₹)",
        min_value=Decimal("0.01"),
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0.01"}
        ),
    )

    payment_method = forms.ChoiceField(
        choices=PaymentMethod.choices,
        initial=PaymentMethod.UPI,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )
