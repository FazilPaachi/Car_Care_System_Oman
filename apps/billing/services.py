from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Length
from django.utils import timezone

from apps.jobcards.choices import JobStatus

from .models import Invoice, InvoiceItem, ItemType, PaymentStatus

MAX_ATTEMPTS = 3
QUANT = Decimal("0.01")


def _next_invoice_number():
    """Build next sequential invoice number for the current year, e.g. INV-2026-0001."""
    prefix = f"INV-{timezone.localdate().year}-"

    last = (
        Invoice.objects.select_for_update()
        .filter(invoice_number__startswith=prefix)
        .order_by(Length("invoice_number").desc(), "-invoice_number")
        .first()
    )

    sequence = int(last.invoice_number.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{sequence:04d}"


def _sync_payment_status(invoice):
    if invoice.payment_status == PaymentStatus.VOID:
        return

    if invoice.total_amount == Decimal("0.00") or invoice.amount_paid >= invoice.total_amount:
        invoice.payment_status = PaymentStatus.PAID
        if invoice.paid_at is None:
            invoice.paid_at = timezone.now()
    elif invoice.amount_paid > Decimal("0.00"):
        invoice.payment_status = PaymentStatus.PARTIAL
        invoice.paid_at = None
    else:
        invoice.payment_status = PaymentStatus.UNPAID
        invoice.paid_at = None


def recalculate_invoice(invoice):
    """Recompute subtotal, GST tax_amount, total_amount, and payment_status."""
    subtotal = (
        invoice.items.filter(is_active=True).aggregate(total=Sum("line_total"))[
            "total"
        ]
        or Decimal("0.00")
    ).quantize(QUANT, rounding=ROUND_HALF_UP)

    invoice.subtotal = subtotal
    if invoice.discount_amount > subtotal:
        invoice.discount_amount = subtotal

    taxable = max(Decimal("0.00"), subtotal - invoice.discount_amount)
    tax_amount = (taxable * invoice.tax_rate / Decimal("100")).quantize(
        QUANT, rounding=ROUND_HALF_UP
    )
    invoice.tax_amount = tax_amount
    invoice.total_amount = (taxable + tax_amount).quantize(
        QUANT, rounding=ROUND_HALF_UP
    )
    _sync_payment_status(invoice)

    invoice.save(
        update_fields=[
            "subtotal",
            "discount_amount",
            "tax_rate",
            "tax_amount",
            "total_amount",
            "payment_status",
            "paid_at",
            "notes",
            "updated_at",
        ]
    )
    return invoice


def create_invoice_for_job_card(
    job_card,
    *,
    tax_rate=Decimal("18.00"),
    discount_amount=Decimal("0.00"),
    notes="",
):
    """Create an invoice from a job card's active non-cancelled services."""
    if hasattr(job_card, "invoice"):
        raise ValidationError("An invoice already exists for this job card.")

    billable_lines = list(
        job_card.services.filter(is_active=True)
        .exclude(status=JobStatus.CANCELLED)
        .select_related("service")
    )
    if not billable_lines:
        raise ValidationError("No billable (non-cancelled) services on this job card.")

    for attempt in range(MAX_ATTEMPTS):
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_number=_next_invoice_number(),
                    job_card=job_card,
                    customer=job_card.customer,
                    tax_rate=tax_rate,
                    discount_amount=discount_amount,
                    notes=notes,
                )

                for line in billable_lines:
                    InvoiceItem.objects.create(
                        invoice=invoice,
                        item_type=ItemType.SERVICE,
                        description=line.service.name,
                        quantity=Decimal("1.00"),
                        unit_price=line.unit_price,
                    )

                return recalculate_invoice(invoice)
        except IntegrityError:
            if attempt == MAX_ATTEMPTS - 1:
                raise


def add_invoice_item(
    invoice, *, item_type, description, quantity, unit_price
):
    """Add a part, consumable, or service line item to an editable invoice."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if not locked.is_editable:
            raise ValidationError("Paid or voided invoices cannot be modified.")

        InvoiceItem.objects.create(
            invoice=locked,
            item_type=item_type,
            description=description.strip(),
            quantity=quantity,
            unit_price=unit_price,
        )
        return recalculate_invoice(locked)


def remove_invoice_item(item):
    """Soft-delete a line item from an editable invoice and recalculate totals."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(
            pk=item.invoice_id, is_active=True
        )
        if not locked.is_editable:
            raise ValidationError("Paid or voided invoices cannot be modified.")

        item.is_active = False
        item.save(update_fields=["is_active", "updated_at"])
        return recalculate_invoice(locked)


def update_invoice_terms(invoice, *, tax_rate, discount_amount, notes=""):
    """Update GST tax rate, discount amount, and notes on an editable invoice."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if not locked.is_editable:
            raise ValidationError("Paid or voided invoices cannot be modified.")

        if discount_amount > locked.subtotal:
            raise ValidationError("Discount cannot exceed the subtotal.")

        locked.tax_rate = tax_rate
        locked.discount_amount = discount_amount
        locked.notes = (notes or "").strip()
        return recalculate_invoice(locked)


def record_payment(invoice, *, amount, payment_method):
    """Record a partial or full payment against an invoice atomically."""
    amount = Decimal(amount).quantize(QUANT, rounding=ROUND_HALF_UP)
    if amount <= Decimal("0.00"):
        raise ValidationError("Payment amount must be greater than zero.")

    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if locked.payment_status == PaymentStatus.VOID:
            raise ValidationError("Cannot record payment on a voided invoice.")
        if locked.payment_status == PaymentStatus.PAID:
            raise ValidationError("This invoice is already fully paid.")

        if amount > locked.balance_due:
            raise ValidationError(
                f"Payment exceeds remaining balance of ₹{locked.balance_due}."
            )

        locked.amount_paid = (locked.amount_paid + amount).quantize(
            QUANT, rounding=ROUND_HALF_UP
        )
        locked.payment_method = payment_method
        _sync_payment_status(locked)
        locked.save(
            update_fields=[
                "amount_paid",
                "payment_method",
                "payment_status",
                "paid_at",
                "updated_at",
            ]
        )
        return locked


def void_invoice(invoice, note=""):
    """Void an invoice (cannot be edited or paid afterward)."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if locked.payment_status == PaymentStatus.VOID:
            raise ValidationError("Invoice is already void.")

        locked.payment_status = PaymentStatus.VOID
        if note:
            suffix = f"\n[Voided] {note.strip()}"
            locked.notes = f"{locked.notes}{suffix}".strip()
        locked.save(update_fields=["payment_status", "notes", "updated_at"])
        return locked
