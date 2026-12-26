from decimal import Decimal

from django.db.models import F, Q, Sum

from apps.core.constants import normalize_registration
from apps.core.currency import quantize_money

from .models import Invoice, PaymentStatus, SaleType


def get_invoices(search="", status="", sale_type="", sale_date=None):
    queryset = Invoice.objects.filter(is_active=True).select_related(
        "customer",
        "job_card",
        "job_card__vehicle",
    )

    if status in PaymentStatus.values:
        queryset = queryset.filter(payment_status=status)

    if sale_type in SaleType.values:
        queryset = queryset.filter(sale_type=sale_type)

    if sale_date:
        queryset = queryset.filter(sale_date=sale_date)

    search = (search or "").strip()
    if search:
        registration = normalize_registration(search)
        queryset = queryset.filter(
            Q(invoice_number__icontains=search)
            | Q(external_bill_no__icontains=search)
            | Q(job_card__job_number__icontains=search)
            | Q(customer__full_name__icontains=search)
            | Q(customer__phone_number__icontains=search)
            | Q(contact_phone__icontains=search)
            | Q(vehicle_plate__icontains=registration)
            | Q(vehicle_make__icontains=search)
            | Q(job_card__vehicle__registration_number__icontains=registration)
        )

    return queryset


def get_billing_summary():
    """Return collected revenue and outstanding balance in one aggregate query."""
    stats = (
        Invoice.objects.filter(is_active=True, is_internal_garage=False)
        .exclude(payment_status=PaymentStatus.VOID)
        .aggregate(
            total_collected=Sum("amount_paid"),
            total_outstanding=Sum(
                F("total_amount") - F("amount_paid"),
                filter=Q(payment_status__in=[PaymentStatus.UNPAID, PaymentStatus.PARTIAL]),
            ),
        )
    )

    return {
        "total_collected": quantize_money(stats["total_collected"] or Decimal("0")),
        "total_outstanding": quantize_money(stats["total_outstanding"] or Decimal("0")),
    }
