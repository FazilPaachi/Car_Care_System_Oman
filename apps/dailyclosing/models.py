from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.billing.models import PaymentMethod
from apps.core.models import BaseModel


class ExpenseCategory(models.TextChoices):
    SUPPLIES = "SUPPLIES", "Supplies / Consumables"
    OIL_STOCK = "OIL_STOCK", "Oil & Filter Stock"
    SALARY_ADVANCE = "SALARY_ADVANCE", "Salary / Staff Advance"
    UTILITIES = "UTILITIES", "Utilities (Water / Electricity)"
    MAINTENANCE = "MAINTENANCE", "Equipment Maintenance"
    FUEL = "FUEL", "Fuel / Transport"
    BANK_FEE = "BANK_FEE", "Bank / POS Charges"
    PETTY_CASH = "PETTY_CASH", "Petty Cash / Misc"
    OTHER = "OTHER", "Other"


class DailyClosingStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CLOSED = "CLOSED", "Closed"


class QuickSalePresetType(models.TextChoices):
    WASH = "WASH", "Wash Price"
    MATERIAL = "MATERIAL", "Counter Material"
    LUBE_OIL = "LUBE_OIL", "Engine Oil"
    LUBE_FILTER = "LUBE_FILTER", "Oil Filter"
    LUBE_PLUG = "LUBE_PLUG", "Plug / Washer"


class Expense(BaseModel):
    expense_date = models.DateField(default=timezone.localdate, db_index=True)

    category = models.CharField(
        max_length=25,
        choices=ExpenseCategory.choices,
        default=ExpenseCategory.PETTY_CASH,
        db_index=True,
    )

    description = models.CharField(max_length=200)

    amount = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH,
        db_index=True,
        help_text="Only Cash expenses reduce expected cash in the drawer",
    )

    receipt_ref = models.CharField(max_length=60, blank=True)
    notes = models.TextField(blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_expenses",
    )

    class Meta:
        ordering = ["-expense_date", "-created_at"]

    def __str__(self):
        return f"{self.expense_date} · {self.description} ({self.amount})"


class DailyClosing(BaseModel):
    closing_date = models.DateField(unique=True, db_index=True)

    status = models.CharField(
        max_length=10,
        choices=DailyClosingStatus.choices,
        default=DailyClosingStatus.OPEN,
        db_index=True,
    )

    opening_cash = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    # Frozen snapshot totals saved when the day is closed
    wash_sales_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    lube_sales_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    material_sales_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    jobcard_sales_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    total_sales = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))

    cash_collected_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    card_collected_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    bank_collected_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    other_collected_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))

    pending_credit_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    garage_wash_count = models.PositiveIntegerField(default=0)

    cash_expenses_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    non_cash_expenses_total = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))

    expected_cash = models.DecimalField(max_digits=13, decimal_places=3, default=Decimal("0.000"))
    counted_cash = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    cash_variance = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)

    # Optional end-of-day bank & custodian cash balance notes
    bank_name = models.CharField(max_length=50, blank=True, default="NBO")
    bank_balance = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)
    custodian_name = models.CharField(max_length=80, blank=True)
    custodian_cash_balance = models.DecimalField(max_digits=13, decimal_places=3, null=True, blank=True)

    notes = models.TextField(blank=True)

    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="closed_days",
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-closing_date"]

    @property
    def is_closed(self):
        return self.status == DailyClosingStatus.CLOSED

    @property
    def variance_label(self):
        if self.cash_variance is None:
            return "Not Counted"
        if self.cash_variance < Decimal("0"):
            return "Short"
        if self.cash_variance > Decimal("0"):
            return "Excess"
        return "Balanced"

    def __str__(self):
        return f"Closing {self.closing_date} ({self.get_status_display()})"


class QuickSalePreset(BaseModel):
    """Editable preset buttons for Wash prices, Materials, and common Lube items."""

    sale_type = models.CharField(
        max_length=20,
        choices=QuickSalePresetType.choices,
        db_index=True,
    )
    name = models.CharField(max_length=100)
    default_price = models.DecimalField(
        max_digits=11,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sale_type", "sort_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["sale_type", "name"],
                name="unique_preset_per_type",
            )
        ]

    def __str__(self):
        return f"{self.get_sale_type_display()}: {self.name} ({self.default_price})"
