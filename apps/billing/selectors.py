from decimal import Decimal

from django.db.models import F, Q, Sum

from apps.core.constants import normalize_registration

from .models import Invoice, PaymentStatus


def get_invoices(search="", status=""):
    queryset = Invoice.objects.filter(is_active=True).select_related(
        "customer",
        "job_card",
        "job_card__vehicle",
    )

    if status in PaymentStatus.values:
        queryset = queryset.filter(payment_status=status)

    search = (search or "").strip()
    if search:
        registration = normalize_registration(search)
        queryset = queryset.filter(
            Q(invoice_number__icontains=search)
            | Q(job_card__job_number__icontains=search)
            | Q(customer__full_name__icontains=search)
            | Q(customer__phone_number__icontains=search)
            | Q(job_card__vehicle__registration_number__icontains=registration)
        )

    return queryset


def get_billing_summary():
    """Return collected revenue and outstanding balance in one aggregate query."""
    stats = Invoice.objects.filter(is_active=True).exclude(
        payment_status=PaymentStatus.VOID
    ).aggregate(
        total_collected=Sum("amount_paid"),
        total_outstanding=Sum(
            F("total_amount") - F("amount_paid"),
            filter=Q(payment_status__in=[PaymentStatus.UNPAID, PaymentStatus.PARTIAL]),
        ),
    )

    return {
        "total_collected": stats["total_collected"] or Decimal("0.00"),
        "total_outstanding": stats["total_outstanding"] or Decimal("0.00"),
    }
