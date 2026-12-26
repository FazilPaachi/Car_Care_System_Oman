from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.billing.models import PaymentMethod
from apps.core.currency import (
    get_currency_symbol,
    get_default_tax_rate,
    get_tax_label,
    money_input_step,
)
from apps.core.forms import CHECKBOX_CLASS, INPUT_CLASS, SELECT_CLASS, TEXTAREA_CLASS

from .models import ExpenseCategory, QuickSalePresetType


class WashQuickSaleForm(forms.Form):
    sale_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
    )
    external_bill_no = forms.CharField(
        required=False,
        max_length=30,
        label="Bill No. (optional)",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "e.g. 22231"}
        ),
    )
    description = forms.CharField(
        initial="Car Wash",
        max_length=200,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS}),
    )
    amount = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        required=False,
        widget=forms.NumberInput(
            attrs={"class": INPUT_CLASS, "min": "0", "placeholder": "1.500"}
        ),
    )
    is_internal_garage = forms.BooleanField(
        required=False,
        label="Internal Garage Wash (no cash)",
        widget=forms.CheckboxInput(attrs={"class": CHECKBOX_CLASS}),
    )
    payment_action = forms.ChoiceField(
        choices=[
            (PaymentMethod.CASH, "Paid (Cash)"),
            (PaymentMethod.CARD, "Paid (Card)"),
            ("PENDING", "Pending (Credit)"),
        ],
        initial=PaymentMethod.CASH,
    )
    notes = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "Optional note"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["amount"].label = f"Amount ({get_currency_symbol()})"
        self.fields["amount"].widget.attrs["step"] = money_input_step()

    def clean(self):
        cleaned = super().clean()
        is_garage = cleaned.get("is_internal_garage")
        amount = cleaned.get("amount") or Decimal("0.000")
        if not is_garage and amount <= Decimal("0"):
            self.add_error("amount", "Enter a wash amount greater than 0 (or check Internal Garage).")
        return cleaned


class LubeQuickSaleForm(forms.Form):
    sale_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
    )
    external_bill_no = forms.CharField(
        required=False,
        max_length=30,
        label="Bill No.",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. 22340"}),
    )
    vehicle_plate = forms.CharField(
        required=False,
        max_length=30,
        label="Vehicle No.",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. 31468"}),
    )
    vehicle_plate_code = forms.CharField(
        required=False,
        max_length=10,
        label="Letters / Code",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. BB"}),
    )
    vehicle_make = forms.CharField(
        required=False,
        max_length=50,
        label="Make",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. Toyota"}),
    )
    contact_phone = forms.CharField(
        required=False,
        max_length=20,
        label="Telephone (optional)",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "8-digit number"}),
    )

    oil_description = forms.CharField(
        required=False,
        max_length=120,
        label="Engine Oil",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. 10000 Shell"}),
    )
    oil_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3, initial=Decimal("0.000"),
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "data-calc": "lube"}),
    )

    filter_description = forms.CharField(
        required=False,
        max_length=120,
        label="Filter",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. Kia - Hyundai"}),
    )
    filter_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3, initial=Decimal("0.000"),
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "data-calc": "lube"}),
    )

    plug_description = forms.CharField(
        required=False,
        max_length=120,
        label="Plug / Washer",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional"}),
    )
    plug_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3, initial=Decimal("0.000"),
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "data-calc": "lube"}),
    )

    labour_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3, initial=Decimal("1.000"),
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "data-calc": "lube"}),
    )

    wash_addon_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3, initial=Decimal("0.000"),
        label="Wash Add-on (same bill)",
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "data-calc": "wash"}),
    )

    tax_rate = forms.DecimalField(
        min_value=Decimal("0"), max_value=Decimal("100"), decimal_places=2,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.01", "min": "0", "data-calc": "rate"}),
    )

    tax_override_amount = forms.DecimalField(
        required=False, min_value=Decimal("0"), decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0", "placeholder": "Optional override"}),
    )
    tax_override_note = forms.CharField(
        required=False, max_length=200,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Reason if overriding"}),
    )

    payment_action = forms.ChoiceField(
        choices=[
            (PaymentMethod.CASH, "Paid (Cash)"),
            (PaymentMethod.CARD, "Paid (Card)"),
            ("PENDING", "Pending (Credit)"),
        ],
        initial=PaymentMethod.CASH,
    )

    def __init__(self, *args, show_override=False, **kwargs):
        super().__init__(*args, **kwargs)
        step = money_input_step()
        tax_label = get_tax_label()
        self.fields["tax_rate"].initial = get_default_tax_rate()
        self.fields["tax_rate"].label = f"{tax_label} (%)"
        self.fields["tax_override_amount"].label = f"{tax_label} Override"
        self.fields["tax_override_note"].label = f"{tax_label} Override Reason"
        for name in (
            "oil_amount", "filter_amount", "plug_amount",
            "labour_amount", "wash_addon_amount", "tax_override_amount",
        ):
            self.fields[name].widget.attrs["step"] = step
        if not show_override:
            self.fields.pop("tax_override_amount", None)
            self.fields.pop("tax_override_note", None)

    def clean(self):
        cleaned = super().clean()
        total = sum(
            (
                cleaned.get(k) or Decimal("0")
                for k in (
                    "oil_amount", "filter_amount", "plug_amount",
                    "labour_amount", "wash_addon_amount",
                )
            ),
            Decimal("0"),
        )
        if total <= Decimal("0"):
            raise forms.ValidationError("Enter at least one amount for the lube sale.")
        override = cleaned.get("tax_override_amount")
        if override is not None and not (cleaned.get("tax_override_note") or "").strip():
            self.add_error("tax_override_note", "Add a reason when overriding tax.")
        return cleaned


class MaterialQuickSaleForm(forms.Form):
    sale_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
    )
    external_bill_no = forms.CharField(
        required=False,
        max_length=30,
        label="Bill No. (optional)",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional"}),
    )
    description = forms.CharField(
        max_length=200,
        label="Material / Product",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "e.g. Air Freshener, Rulex Flushing"}
        ),
    )
    quantity = forms.DecimalField(
        initial=Decimal("1.000"),
        min_value=Decimal("0.001"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.001", "min": "0.001"}),
    )
    unit_price = forms.DecimalField(
        min_value=Decimal("0.001"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0.001"}),
    )
    payment_action = forms.ChoiceField(
        choices=[
            (PaymentMethod.CASH, "Paid (Cash)"),
            (PaymentMethod.CARD, "Paid (Card)"),
            ("PENDING", "Pending (Credit)"),
        ],
        initial=PaymentMethod.CASH,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit_price"].label = f"Unit Price ({get_currency_symbol()})"
        self.fields["unit_price"].widget.attrs["step"] = money_input_step()


class ExpenseForm(forms.Form):
    expense_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": INPUT_CLASS}),
    )
    category = forms.ChoiceField(
        choices=ExpenseCategory.choices,
        initial=ExpenseCategory.PETTY_CASH,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )
    description = forms.CharField(
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "e.g. Oil stock purchase, electricity bill"}
        ),
    )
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
    receipt_ref = forms.CharField(
        required=False,
        max_length=60,
        label="Receipt / Ref (optional)",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Voucher #"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": TEXTAREA_CLASS, "rows": 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["amount"].label = f"Amount ({get_currency_symbol()})"
        self.fields["amount"].widget.attrs["step"] = money_input_step()


class DailyClosingForm(forms.Form):
    opening_cash = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )
    counted_cash = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )
    bank_name = forms.CharField(
        required=False,
        max_length=50,
        initial="NBO",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. NBO"}),
    )
    bank_balance = forms.DecimalField(
        required=False,
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional"}),
    )
    custodian_name = forms.CharField(
        required=False,
        max_length=80,
        label="Cash Custodian (optional)",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Staff name"}),
    )
    custodian_cash_balance = forms.DecimalField(
        required=False,
        decimal_places=3,
        label="Cash in Hand (optional)",
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": TEXTAREA_CLASS,
                "rows": 3,
                "placeholder": "Required if there is a Short / Excess difference.",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        symbol = get_currency_symbol()
        step = money_input_step()
        for name, label in (
            ("opening_cash", f"Opening Cash ({symbol})"),
            ("counted_cash", f"Counted Cash in Drawer ({symbol})"),
            ("bank_balance", f"Bank Balance ({symbol})"),
            ("custodian_cash_balance", f"Cash in Hand ({symbol})"),
        ):
            self.fields[name].label = label
            self.fields[name].widget.attrs["step"] = step


class QuickSalePresetForm(forms.Form):
    sale_type = forms.ChoiceField(
        choices=QuickSalePresetType.choices,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )
    name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. Standard Wash"}),
    )
    default_price = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )
    sort_order = forms.IntegerField(
        initial=0,
        min_value=0,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["default_price"].label = f"Default Price ({get_currency_symbol()})"
        self.fields["default_price"].widget.attrs["step"] = money_input_step()
