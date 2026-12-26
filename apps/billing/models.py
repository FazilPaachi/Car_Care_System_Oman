from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import BaseModel
from apps.customers.models import Customer
from apps.jobcards.models import JobCard


class PaymentStatus(models.TextChoices):
    UNPAID = "UNPAID", "Unpaid"
    PARTIAL = "PARTIAL", "Partially Paid"
    PAID = "PAID", "Paid"
    VOID = "VOID", "Void"


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "Cash"
    UPI = "UPI", "UPI"
    CARD = "CARD", "Card"
    BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"


class ItemType(models.TextChoices):
    SERVICE = "SERVICE", "Service / Labor"
    PART = "PART", "Part / Consumable"
    OTHER = "OTHER", "Other"


class Invoice(BaseModel):
    invoice_number = models.CharField(max_length=25, unique=True)

    job_card = models.OneToOneField(
        JobCard,
        on_delete=models.PROTECT,
        related_name="invoice",
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("18.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text="GST percentage (e.g. 18.00 for 18%)",
    )

    tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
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
    )

    amount_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    paid_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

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
        if self.discount_amount > self.subtotal and self.subtotal > Decimal("0.00"):
            raise ValidationError(
                {"discount_amount": "Discount cannot exceed the subtotal."}
            )

    @property
    def taxable_amount(self):
        return max(Decimal("0.00"), self.subtotal - self.discount_amount)

    @property
    def balance_due(self):
        if self.payment_status == PaymentStatus.VOID:
            return Decimal("0.00")
        return max(Decimal("0.00"), self.total_amount - self.amount_paid)

    @property
    def half_tax_rate(self):
        return (self.tax_rate / Decimal("2")).quantize(Decimal("0.01"))

    @property
    def half_tax_amount(self):
        return (self.tax_amount / Decimal("2")).quantize(Decimal("0.01"))

    @property
    def is_editable(self):
        return self.payment_status not in (PaymentStatus.PAID, PaymentStatus.VOID)

    def __str__(self):
        return self.invoice_number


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

    description = models.CharField(max_length=200)

    quantity = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    line_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        self.line_total = (self.quantity * self.unit_price).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.description} ({self.quantity} × {self.unit_price})"
