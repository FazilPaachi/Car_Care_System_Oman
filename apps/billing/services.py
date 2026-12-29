from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Length
from django.utils import timezone

from apps.core.currency import (
    format_money,
    get_default_tax_rate,
    money_quant,
    quantize_money,
)
from apps.jobcards.choices import JobStatus

from .models import (
    Invoice,
    InvoiceItem,
    ItemCategory,
    ItemType,
    Payment,
    PaymentMethod,
    PaymentStatus,
    SaleType,
)

MAX_ATTEMPTS = 3


def _next_invoice_number(prefix_tag="INV"):
    """Build next sequential number for the current year, e.g. INV-2026-0001."""
    prefix = f"{prefix_tag}-{timezone.localdate().year}-"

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

    if invoice.is_internal_garage:
        invoice.payment_status = PaymentStatus.PAID
        if invoice.paid_at is None:
            invoice.paid_at = timezone.now()
        return

    zero = Decimal("0")
    if invoice.total_amount == zero or invoice.amount_paid >= invoice.total_amount:
        invoice.payment_status = PaymentStatus.PAID
        if invoice.paid_at is None:
            invoice.paid_at = timezone.now()
    elif invoice.amount_paid > zero:
        invoice.payment_status = PaymentStatus.PARTIAL
        invoice.paid_at = None
    else:
        invoice.payment_status = PaymentStatus.UNPAID
        invoice.paid_at = None


def _recompute_amount_paid(invoice):
    """Synchronize Invoice.amount_paid & latest payment_method from active Payment rows."""
    active_payments = invoice.payments.filter(is_active=True).order_by(
        "-payment_date", "-paid_at", "-created_at"
    )
    total_paid = active_payments.aggregate(total=Sum("amount"))["total"] or Decimal(
        "0"
    )
    invoice.amount_paid = quantize_money(total_paid)
    latest = active_payments.first()
    invoice.payment_method = latest.payment_method if latest else ""


def recalculate_invoice(invoice, *, tax_amount_override=None, override_note=""):
    """Recompute subtotal, tax_amount, total_amount, and payment_status."""
    subtotal = quantize_money(
        invoice.items.filter(is_active=True).aggregate(total=Sum("line_total"))["total"]
        or Decimal("0")
    )

    invoice.subtotal = subtotal
    if invoice.discount_amount > subtotal:
        invoice.discount_amount = subtotal

    taxable = max(Decimal("0"), subtotal - invoice.discount_amount)

    if invoice.is_internal_garage:
        invoice.tax_amount = quantize_money(0)
        invoice.tax_override = False
        invoice.total_amount = quantize_money(0)
    elif tax_amount_override is not None:
        override_val = quantize_money(tax_amount_override)
        if override_val < Decimal("0"):
            raise ValidationError("Tax override cannot be negative.")
        invoice.tax_amount = override_val
        invoice.tax_override = True
        if override_note:
            stamp = f"[VAT Override -> {format_money(override_val)}] {override_note.strip()}"
            invoice.notes = f"{invoice.notes}\n{stamp}".strip() if invoice.notes else stamp
        invoice.total_amount = quantize_money(taxable + invoice.tax_amount)
    elif invoice.tax_override:
        invoice.total_amount = quantize_money(taxable + invoice.tax_amount)
    else:
        invoice.tax_amount = quantize_money(taxable * invoice.tax_rate / Decimal("100"))
        invoice.total_amount = quantize_money(taxable + invoice.tax_amount)

    _sync_payment_status(invoice)

    invoice.save(
        update_fields=[
            "subtotal",
            "discount_amount",
            "tax_rate",
            "tax_amount",
            "tax_override",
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
    tax_rate=None,
    discount_amount=Decimal("0"),
    notes="",
    sale_date=None,
    created_by=None,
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

    resolved_tax_rate = get_default_tax_rate() if tax_rate is None else Decimal(str(tax_rate))
    resolved_discount = quantize_money(discount_amount or Decimal("0"))
    resolved_date = sale_date or timezone.localdate()

    for attempt in range(MAX_ATTEMPTS):
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_number=_next_invoice_number("INV"),
                    sale_type=SaleType.JOB_CARD,
                    sale_date=resolved_date,
                    job_card=job_card,
                    customer=job_card.customer,
                    tax_rate=resolved_tax_rate,
                    discount_amount=resolved_discount,
                    notes=notes,
                    created_by=created_by if getattr(created_by, "is_authenticated", False) else None,
                )

                for line in billable_lines:
                    InvoiceItem.objects.create(
                        invoice=invoice,
                        item_type=ItemType.SERVICE,
                        item_category=ItemCategory.LABOUR,
                        description=line.service.name,
                        quantity=Decimal("1.000"),
                        unit_price=line.unit_price,
                    )

                return recalculate_invoice(invoice)
        except IntegrityError:
            if attempt == MAX_ATTEMPTS - 1:
                raise


def create_quick_sale(
    *,
    sale_type,
    items,
    sale_date=None,
    external_bill_no="",
    vehicle_plate="",
    vehicle_plate_code="",
    vehicle_make="",
    contact_phone="",
    customer=None,
    is_internal_garage=False,
    tax_rate=None,
    tax_amount_override=None,
    tax_override_note="",
    discount_amount=Decimal("0"),
    payment_method=None,
    payment_reference="",
    notes="",
    created_by=None,
):
    """
    Create a counter sale (Wash, Lube, or Material) without requiring a JobCard.

    `items` is a list of dicts with keys:
      item_type, item_category, description, quantity, unit_price
    If `payment_method` is provided and not internal garage, the invoice is paid immediately.
    """
    if sale_type not in (SaleType.WASH, SaleType.LUBE, SaleType.MATERIAL):
        raise ValidationError("Quick sale type must be Wash, Lube, or Material.")

    valid_items = [item for item in items if item.get("description")]
    if not valid_items and not is_internal_garage:
        raise ValidationError("Add at least one item or amount to create a quick sale.")

    resolved_date = sale_date or timezone.localdate()
    resolved_tax_rate = (
        Decimal("0.00")
        if tax_rate is None
        else Decimal(str(tax_rate))
    )
    prefix_map = {
        SaleType.WASH: "WSH",
        SaleType.LUBE: "LUB",
        SaleType.MATERIAL: "MAT",
    }
    user_obj = created_by if getattr(created_by, "is_authenticated", False) else None

    for attempt in range(MAX_ATTEMPTS):
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_number=_next_invoice_number(prefix_map[sale_type]),
                    sale_type=sale_type,
                    sale_date=resolved_date,
                    external_bill_no=(external_bill_no or "").strip(),
                    customer=customer,
                    vehicle_plate=(vehicle_plate or "").strip().upper(),
                    vehicle_plate_code=(vehicle_plate_code or "").strip().upper(),
                    vehicle_make=(vehicle_make or "").strip(),
                    contact_phone=(contact_phone or "").strip(),
                    is_internal_garage=bool(is_internal_garage),
                    tax_rate=resolved_tax_rate,
                    discount_amount=quantize_money(discount_amount or Decimal("0")),
                    notes=(notes or "").strip(),
                    created_by=user_obj,
                )

                if valid_items:
                    from apps.inventory.services import deduct_stock_for_sale_item

                    for item in valid_items:
                        qty = Decimal(str(item.get("quantity", "1")))
                        price = quantize_money(item.get("unit_price", "0"))
                        item_type = item.get("item_type", ItemType.SERVICE)
                        item_category = item.get("item_category", ItemCategory.GENERAL)
                        desc = item["description"].strip()
                        InvoiceItem.objects.create(
                            invoice=invoice,
                            item_type=item_type,
                            item_category=item_category,
                            description=desc,
                            quantity=qty,
                            unit_price=price,
                        )
                        if item_type == ItemType.PART and not is_internal_garage:
                            deduct_stock_for_sale_item(
                                description=desc,
                                quantity=qty,
                                category=item_category,
                                reference=invoice.external_bill_no or invoice.invoice_number,
                                user=user_obj,
                            )
                elif is_internal_garage:
                    InvoiceItem.objects.create(
                        invoice=invoice,
                        item_type=ItemType.SERVICE,
                        item_category=ItemCategory.WASH,
                        description="Internal Garage Wash",
                        quantity=Decimal("1.000"),
                        unit_price=Decimal("0.000"),
                    )

                invoice = recalculate_invoice(
                    invoice,
                    tax_amount_override=tax_amount_override,
                    override_note=tax_override_note,
                )

                if (
                    not invoice.is_internal_garage
                    and payment_method
                    and invoice.total_amount > Decimal("0")
                ):
                    invoice = record_payment(
                        invoice,
                        amount=invoice.total_amount,
                        payment_method=payment_method,
                        payment_date=resolved_date,
                        reference=payment_reference,
                        recorded_by=user_obj,
                    )

                return invoice
        except IntegrityError:
            if attempt == MAX_ATTEMPTS - 1:
                raise


def add_invoice_item(
    invoice,
    *,
    item_type,
    description,
    quantity,
    unit_price,
    item_category=ItemCategory.GENERAL,
):
    """Add a part, consumable, or service line item to an editable invoice."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if not locked.is_editable:
            raise ValidationError("Paid or voided invoices cannot be modified.")

        InvoiceItem.objects.create(
            invoice=locked,
            item_type=item_type,
            item_category=item_category,
            description=description.strip(),
            quantity=quantity,
            unit_price=quantize_money(unit_price),
        )
        if item_type == ItemType.PART and not locked.is_internal_garage:
            from apps.inventory.services import deduct_stock_for_sale_item

            deduct_stock_for_sale_item(
                description=description.strip(),
                quantity=quantity,
                category=item_category,
                reference=locked.external_bill_no or locked.invoice_number,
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


def update_invoice_terms(
    invoice,
    *,
    tax_rate,
    discount_amount,
    notes="",
    tax_amount_override=None,
    override_note="",
    can_override_tax=False,
):
    """Update tax rate, discount amount, optional tax override, and notes on an editable invoice."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if not locked.is_editable:
            raise ValidationError("Paid or voided invoices cannot be modified.")

        discount_amount = quantize_money(discount_amount)
        if discount_amount > locked.subtotal:
            raise ValidationError("Discount cannot exceed the subtotal.")

        locked.tax_rate = tax_rate
        locked.discount_amount = discount_amount
        locked.notes = (notes or "").strip()

        if tax_amount_override is not None:
            if not can_override_tax:
                raise ValidationError("Only Managers or Admins may override tax amounts.")
            return recalculate_invoice(
                locked,
                tax_amount_override=tax_amount_override,
                override_note=override_note,
            )

        locked.tax_override = False
        return recalculate_invoice(locked)


def record_payment(
    invoice,
    *,
    amount,
    payment_method,
    payment_date=None,
    reference="",
    notes="",
    recorded_by=None,
):
    """Record a partial or full Payment ledger entry against an invoice atomically."""
    amount = quantize_money(amount)
    if amount <= Decimal("0"):
        raise ValidationError("Payment amount must be greater than zero.")

    resolved_date = payment_date or timezone.localdate()
    user_obj = recorded_by if getattr(recorded_by, "is_authenticated", False) else None

    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk, is_active=True)
        if locked.payment_status == PaymentStatus.VOID:
            raise ValidationError("Cannot record payment on a voided invoice.")
        if locked.is_internal_garage:
            raise ValidationError("Internal garage entries do not accept payments.")
        if locked.payment_status == PaymentStatus.PAID:
            raise ValidationError("This invoice is already fully paid.")

        if amount > locked.balance_due:
            raise ValidationError(
                f"Payment exceeds remaining balance of {format_money(locked.balance_due)}."
            )

        Payment.objects.create(
            invoice=locked,
            amount=amount,
            payment_method=payment_method,
            payment_date=resolved_date,
            paid_at=timezone.now(),
            reference=(reference or "").strip(),
            notes=(notes or "").strip(),
            recorded_by=user_obj,
        )
        _recompute_amount_paid(locked)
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


def reverse_payment(payment, *, reason=""):
    """Soft-delete a mistaken Payment record and resync its invoice totals (Manager/Admin)."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(
            pk=payment.invoice_id, is_active=True
        )
        if locked.payment_status == PaymentStatus.VOID:
            raise ValidationError("Cannot reverse payment on a voided invoice.")

        payment.is_active = False
        if reason:
            payment.notes = f"{payment.notes} [Reversed: {reason.strip()}]".strip()
        payment.save(update_fields=["is_active", "notes", "updated_at"])

        _recompute_amount_paid(locked)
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
