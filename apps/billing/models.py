from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.currency import get_default_tax_rate, money_quant, quantize_money
from apps.core.models import BaseModel
from apps.customers.models import Customer
from apps.jobcards.models import JobCard


class SaleType(models.TextChoices):
    JOB_CARD = "JOB_CARD", "Job Card"
    LUBE = "LUBE", "Lube Service"
    WASH = "WASH", "Car Wash"
    MATERIAL = "MATERIAL", "Counter Material"


class PaymentStatus(models.TextChoices):
    UNPAID = "UNPAID", "Unpaid"
    PARTIAL = "PARTIAL", "Partially Paid"
    PAID = "PAID", "Paid"
    VOID = "VOID", "Void"


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "Cash"
    CARD = "CARD", "Card"
    BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
    UPI = "UPI", "UPI"


class ItemType(models.TextChoices):
    SERVICE = "SERVICE", "Service / Labor"
    PART = "PART", "Part / Consumable"
    OTHER = "OTHER", "Other"


class ItemCategory(models.TextChoices):
    GENERAL = "", "General"
    OIL = "OIL", "Engine Oil"
    FILTER = "FILTER", "Filter"
    PLUG = "PLUG", "Plug / Washer"
    LABOUR = "LABOUR", "Labour"
    WASH = "WASH", "Car Wash"
    MATERIAL = "MATERIAL", "Counter Material"


class Invoice(BaseModel):
    invoice_number = models.CharField(max_length=25, unique=True)

    sale_type = models.CharField(
        max_length=15,
        choices=SaleType.choices,
        default=SaleType.JOB_CARD,
        db_index=True,
    )

    sale_date = models.DateField(
        default=timezone.localdate,
        db_index=True,
        help_text="Business date for daily sales and cash closing reports",
    )

    external_bill_no = models.CharField(
        max_length=30,
        blank=True,
        db_index=True,
        help_text="Optional paper bill book number (e.g. 22231)",
    )

    job_card = models.OneToOneField(
        JobCard,
        on_delete=models.PROTECT,
        related_name="invoice",
        null=True,
        blank=True,
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="invoices",
        null=True,
        blank=True,
    )

    # Lightweight walk-in snapshot fields so quick lube/wash sales don't require full CRM rows
    vehicle_plate = models.CharField(max_length=30, blank=True)
    vehicle_plate_code = models.CharField(max_length=10, blank=True)
    vehicle_make = models.CharField(max_length=50, blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)

    is_internal_garage = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Internal workshop / garage wash (excluded from revenue and cash expected)",
    )

    subtotal = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    discount_amount = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=get_default_tax_rate,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text="Tax percentage (e.g. 5.00 for 5% VAT or 18.00 for 18% GST)",
    )

    tax_amount = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    tax_override = models.BooleanField(
        default=False,
        help_text="True when Manager/Admin manually adjusted the calculated tax amount",
    )

    total_amount = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    payment_status = models.CharField(
        max_length=15,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        blank=True,
        help_text="Most recent payment method (full history lives in Payment records)",
    )

    amount_paid = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    paid_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_invoices",
    )

    class Meta:
        ordering = ["-sale_date", "-created_at"]

    def clean(self):
        super().clean()
        if (
            self.job_card_id
            and self.customer_id
            and self.job_card.customer_id != self.customer_id
        ):
            raise ValidationError(
                {"customer": "Invoice customer must match the job card's customer."}
            )
        if self.discount_amount > self.subtotal and self.subtotal > Decimal("0"):
            raise ValidationError(
                {"discount_amount": "Discount cannot exceed the subtotal."}
            )

    @property
    def taxable_amount(self):
        return max(Decimal("0"), self.subtotal - self.discount_amount)

    @property
    def balance_due(self):
        if self.payment_status == PaymentStatus.VOID or self.is_internal_garage:
            return Decimal("0").quantize(money_quant())
        return max(Decimal("0"), self.total_amount - self.amount_paid).quantize(
            money_quant()
        )

    @property
    def half_tax_rate(self):
        return (self.tax_rate / Decimal("2")).quantize(Decimal("0.01"))

    @property
    def half_tax_amount(self):
        return quantize_money(self.tax_amount / Decimal("2"))

    @property
    def display_customer(self):
        if self.customer_id:
            return self.customer.full_name
        if self.is_internal_garage:
            return "Internal Garage"
        return "Walk-in Customer"

    @property
    def display_phone(self):
        if self.customer_id and self.customer.phone_number:
            return self.customer.phone_number
        return self.contact_phone

    @property
    def display_vehicle(self):
        if self.job_card_id:
            return self.job_card.vehicle.registration_number
        parts = [p for p in (self.vehicle_plate, self.vehicle_plate_code) if p]
        return " ".join(parts)

    @property
    def is_editable(self):
        return self.payment_status not in (PaymentStatus.PAID, PaymentStatus.VOID)

    def __str__(self):
        return self.external_bill_no or self.invoice_number


class InvoiceItem(BaseModel):
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="items",
    )

    item_type = models.CharField(
        max_length=15,
        choices=ItemType.choices,
        default=ItemType.PART,
    )

    item_category = models.CharField(
        max_length=15,
        choices=ItemCategory.choices,
        default=ItemCategory.GENERAL,
        blank=True,
        db_index=True,
    )

    description = models.CharField(max_length=200)

    quantity = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        default=Decimal("1.000"),
        validators=[MinValueValidator(Decimal("0.001"))],
    )

    unit_price = models.DecimalField(
        max_digits=11,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    line_total = models.DecimalField(
        max_digits=13,
        decimal_places=3,
        default=Decimal("0.000"),
    )

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        self.line_total = quantize_money(self.quantity * self.unit_price)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.description} ({self.quantity} × {self.unit_price})"


class Payment(BaseModel):
    """Immutable-style payment ledger entry supporting split payments and daily cash closing."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="payments",
    )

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
    )

    payment_date = models.DateField(
        default=timezone.localdate,
        db_index=True,
        help_text="Business date when payment was received (used in Daily Closing)",
    )

    paid_at = models.DateTimeField(default=timezone.now)

    reference = models.CharField(
        max_length=60,
        blank=True,
        help_text="Optional card slip / NBO terminal / bank transfer reference",
    )

    notes = models.CharField(max_length=200, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )

    class Meta:
        ordering = ["-payment_date", "-paid_at"]

    def __str__(self):
        return f"{self.invoice} · {self.get_payment_method_display()} · {self.amount}"
