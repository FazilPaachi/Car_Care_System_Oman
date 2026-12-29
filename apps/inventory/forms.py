from decimal import Decimal

from django import forms

from apps.core.currency import get_currency_symbol, money_input_step
from apps.core.forms import INPUT_CLASS, SELECT_CLASS, TEXTAREA_CLASS

from .models import StockItem, StockMovementType


class StockItemForm(forms.ModelForm):
    class Meta:
        model = StockItem
        fields = (
            "name",
            "sku",
            "category",
            "unit",
            "quantity",
            "reorder_level",
            "cost_price",
            "selling_price",
            "supplier_name",
            "notes",
        )
        widgets = {
            "name": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "e.g. Shell Helix 5W-30 (4L)"}),
            "sku": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional SKU / code"}),
            "category": forms.Select(attrs={"class": SELECT_CLASS}),
            "unit": forms.Select(attrs={"class": SELECT_CLASS}),
            "quantity": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.001", "min": "0"}),
            "reorder_level": forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.001", "min": "0"}),
            "cost_price": forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
            "selling_price": forms.NumberInput(attrs={"class": INPUT_CLASS, "min": "0"}),
            "supplier_name": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Optional supplier"}),
            "notes": forms.Textarea(attrs={"class": TEXTAREA_CLASS, "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        symbol = get_currency_symbol()
        step = money_input_step()
        self.fields["cost_price"].label = f"Cost Price ({symbol})"
        self.fields["selling_price"].label = f"Selling Price ({symbol})"
        self.fields["cost_price"].widget.attrs["step"] = step
        self.fields["selling_price"].widget.attrs["step"] = step


class StockAdjustForm(forms.Form):
    movement_type = forms.ChoiceField(
        choices=StockMovementType.choices,
        initial=StockMovementType.RESTOCK,
        widget=forms.Select(attrs={"class": SELECT_CLASS}),
    )
    quantity = forms.DecimalField(
        min_value=Decimal("0.000"),
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": INPUT_CLASS, "step": "0.001", "min": "0"}),
    )
    reference = forms.CharField(
        required=False,
        max_length=60,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "PO / Bill Ref (optional)"}),
    )
    note = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Reason or supplier note"}),
    )
