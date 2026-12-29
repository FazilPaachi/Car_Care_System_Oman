from decimal import Decimal

from django.db.models import F, Prefetch, Q, Sum

from apps.billing.models import (
    Invoice,
    InvoiceItem,
    ItemCategory,
    Payment,
    PaymentMethod,
    PaymentStatus,
    SaleType,
)
from apps.core.currency import quantize_money

from .models import DailyClosing, DailyClosingStatus, Expense


def get_suggested_opening_cash(target_date):
    """Suggest opening cash from the most recent prior closed day's counted cash."""
    prev = (
        DailyClosing.objects.filter(
            is_active=True,
            closing_date__lt=target_date,
            status=DailyClosingStatus.CLOSED,
            counted_cash__isnull=False,
        )
        .order_by("-closing_date")
        .first()
    )
    return quantize_money(prev.counted_cash) if prev else quantize_money(0)


def compute_daily_summary(target_date, opening_cash=None):
    """
    Compute live sales, payment method breakdown, expenses, pending credit bills,
    and expected cash for `target_date` without double-counting combo Lube+Wash bills.
    """
    closing = DailyClosing.objects.filter(
        closing_date=target_date, is_active=True
    ).first()

    if opening_cash is None:
        if closing is not None:
            opening_cash = quantize_money(closing.opening_cash)
        else:
            opening_cash = get_suggested_opening_cash(target_date)
    else:
        opening_cash = quantize_money(opening_cash)

    # All non-void invoices for the business date
    day_invoices = (
        Invoice.objects.filter(is_active=True, sale_date=target_date)
        .exclude(payment_status=PaymentStatus.VOID)
        .select_related("customer", "job_card", "job_card__vehicle")
        .prefetch_related(
            Prefetch(
                "items",
                queryset=InvoiceItem.objects.filter(is_active=True).order_by(
                    "created_at"
                ),
            ),
            Prefetch(
                "payments",
                queryset=Payment.objects.filter(is_active=True).order_by("paid_at"),
            ),
        )
        .order_by("external_bill_no", "created_at")
    )

    garage_washes = [inv for inv in day_invoices if inv.is_internal_garage]
    revenue_invoices = [inv for inv in day_invoices if not inv.is_internal_garage]

    wash_sales_total = Decimal("0")
    lube_sales_total = Decimal("0")
    lube_oil_total = Decimal("0")
    lube_filter_total = Decimal("0")
    lube_plug_total = Decimal("0")
    lube_material_total = Decimal("0")
    lube_labour_total = Decimal("0")
    lube_tax_total = Decimal("0")
    material_sales_total = Decimal("0")
    material_tax_total = Decimal("0")
    material_discount_total = Decimal("0")
    jobcard_sales_total = Decimal("0")
    discount_total = Decimal("0")
    tax_total = Decimal("0")

    pending_invoices = []
    lube_invoices = []
    material_lines = []
    wash_invoices = []
    jobcard_invoices = []

    for inv in revenue_invoices:
        discount_total += inv.discount_amount
        tax_total += inv.tax_amount

        if inv.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PARTIAL):
            pending_invoices.append(inv)

        if inv.sale_type == SaleType.LUBE:
            lube_invoices.append(inv)
            lube_tax_total += inv.tax_amount
            inv_lube_non_wash = Decimal("0")
            for item in inv.items.all():
                if item.item_category == ItemCategory.WASH:
                    # Wash add-on recorded on a Lube bill counts in Wash bucket once
                    wash_sales_total += item.line_total
                else:
                    inv_lube_non_wash += item.line_total
                    if item.item_category == ItemCategory.OIL:
                        lube_oil_total += item.line_total
                    elif item.item_category == ItemCategory.FILTER:
                        lube_filter_total += item.line_total
                    elif item.item_category == ItemCategory.PLUG:
                        lube_plug_total += item.line_total
                    elif item.item_category == ItemCategory.MATERIAL:
                        lube_material_total += item.line_total
                    elif item.item_category == ItemCategory.LABOUR:
                        lube_labour_total += item.line_total
            # Net lube contribution includes lube tax minus lube discount
            lube_sales_total += max(
                Decimal("0"), inv_lube_non_wash - inv.discount_amount + inv.tax_amount
            )

        elif inv.sale_type == SaleType.WASH:
            wash_invoices.append(inv)
            wash_sales_total += inv.total_amount

        elif inv.sale_type == SaleType.MATERIAL:
            material_sales_total += inv.total_amount
            material_tax_total += inv.tax_amount
            material_discount_total += inv.discount_amount
            for item in inv.items.all():
                material_lines.append((inv, item))

        else:
            jobcard_invoices.append(inv)
            jobcard_sales_total += inv.total_amount

    # Payments received on target_date (exact cash vs card/bank tracking)
    day_payments_qs = (
        Payment.objects.filter(
            is_active=True,
            payment_date=target_date,
            invoice__is_active=True,
        )
        .exclude(invoice__payment_status=PaymentStatus.VOID)
        .select_related(
            "invoice",
            "invoice__customer",
            "invoice__job_card",
            "invoice__job_card__vehicle",
            "recorded_by",
        )
        .order_by("paid_at", "created_at")
    )

    payment_totals = day_payments_qs.aggregate(
        cash=Sum("amount", filter=Q(payment_method=PaymentMethod.CASH)),
        card=Sum("amount", filter=Q(payment_method=PaymentMethod.CARD)),
        bank=Sum("amount", filter=Q(payment_method=PaymentMethod.BANK_TRANSFER)),
        upi=Sum("amount", filter=Q(payment_method=PaymentMethod.UPI)),
    )

    cash_collected = quantize_money(payment_totals["cash"] or 0)
    card_collected = quantize_money(payment_totals["card"] or 0)
    bank_collected = quantize_money(payment_totals["bank"] or 0)
    other_collected = quantize_money(payment_totals["upi"] or 0)
    total_non_cash_collected = quantize_money(
        card_collected + bank_collected + other_collected
    )

    # Expenses on target_date
    expenses = list(
        Expense.objects.filter(is_active=True, expense_date=target_date).select_related(
            "recorded_by"
        )
    )
    cash_expenses = quantize_money(
        sum(
            (e.amount for e in expenses if e.payment_method == PaymentMethod.CASH),
            Decimal("0"),
        )
    )
    non_cash_expenses = quantize_money(
        sum(
            (e.amount for e in expenses if e.payment_method != PaymentMethod.CASH),
            Decimal("0"),
        )
    )

    wash_sales_total = quantize_money(wash_sales_total)
    lube_sales_total = quantize_money(lube_sales_total)
    material_sales_total = quantize_money(material_sales_total)
    jobcard_sales_total = quantize_money(jobcard_sales_total)
    total_sales = quantize_money(
        wash_sales_total + lube_sales_total + material_sales_total + jobcard_sales_total
    )

    pending_credit_total = quantize_money(
        sum((inv.balance_due for inv in pending_invoices), Decimal("0"))
    )

    # Exact drawer cash calculation
    expected_cash = quantize_money(opening_cash + cash_collected - cash_expenses)

    # Counted cash & variance (only from existing DailyClosing record if entered)
    counted_cash = (
        quantize_money(closing.counted_cash)
        if closing and closing.counted_cash is not None
        else None
    )
    cash_variance = (
        quantize_money(counted_cash - expected_cash)
        if counted_cash is not None
        else None
    )

    # Prior-day collections settled today (helps reconcile Sales vs Payments collected)
    prior_day_collected = quantize_money(
        day_payments_qs.exclude(invoice__sale_date=target_date).aggregate(
            total=Sum("amount")
        )["total"]
        or 0
    )
    prior_day_cash_collected = quantize_money(
        day_payments_qs.exclude(invoice__sale_date=target_date)
        .filter(payment_method=PaymentMethod.CASH)
        .aggregate(total=Sum("amount"))["total"]
        or 0
    )

    day_payments = list(day_payments_qs)

    return {
        "date": target_date,
        "closing": closing,
        "opening_cash": opening_cash,
        "wash_sales_total": wash_sales_total,
        "lube_sales_total": lube_sales_total,
        "lube_oil_total": quantize_money(lube_oil_total),
        "lube_filter_total": quantize_money(lube_filter_total),
        "lube_plug_total": quantize_money(lube_plug_total),
        "lube_material_total": quantize_money(lube_material_total),
        "lube_labour_total": quantize_money(lube_labour_total),
        "lube_tax_total": quantize_money(lube_tax_total),
        "material_sales_total": material_sales_total,
        "material_tax_total": quantize_money(material_tax_total),
        "material_discount_total": quantize_money(material_discount_total),
        "jobcard_sales_total": jobcard_sales_total,
        "total_sales": total_sales,
        "discount_total": quantize_money(discount_total),
        "tax_total": quantize_money(tax_total),
        "cash_collected_total": cash_collected,
        "card_collected_total": card_collected,
        "bank_collected_total": bank_collected,
        "other_collected_total": other_collected,
        "non_cash_collected_total": total_non_cash_collected,
        "prior_day_collected_total": prior_day_collected,
        "prior_day_cash_collected_total": prior_day_cash_collected,
        "pending_credit_total": pending_credit_total,
        "garage_wash_count": len(garage_washes),
        "cash_expenses_total": cash_expenses,
        "non_cash_expenses_total": non_cash_expenses,
        "total_expenses": quantize_money(cash_expenses + non_cash_expenses),
        "expected_cash": expected_cash,
        "counted_cash": counted_cash,
        "cash_variance": cash_variance,
        "lube_invoices": lube_invoices,
        "wash_invoices": wash_invoices,
        "garage_washes": garage_washes,
        "material_lines": material_lines,
        "jobcard_invoices": jobcard_invoices,
        "day_payments": day_payments,
        "pending_invoices": pending_invoices,
        "expenses": expenses,
        "invoice_count": len(day_invoices),
    }


def get_period_report(start_date, end_date):
    """Aggregate daily summaries over a date range for Weekly / Monthly reports."""
    dates = set(
        Invoice.objects.filter(
            is_active=True, sale_date__range=(start_date, end_date)
        )
        .exclude(payment_status=PaymentStatus.VOID)
        .values_list("sale_date", flat=True)
    )
    dates.update(
        Payment.objects.filter(
            is_active=True, payment_date__range=(start_date, end_date)
        ).values_list("payment_date", flat=True)
    )
    dates.update(
        Expense.objects.filter(
            is_active=True, expense_date__range=(start_date, end_date)
        ).values_list("expense_date", flat=True)
    )

    rows = []
    totals = {
        "wash": Decimal("0"),
        "lube": Decimal("0"),
        "material": Decimal("0"),
        "jobcard": Decimal("0"),
        "sales": Decimal("0"),
        "cash_collected": Decimal("0"),
        "card_collected": Decimal("0"),
        "bank_collected": Decimal("0"),
        "cash_expenses": Decimal("0"),
        "non_cash_expenses": Decimal("0"),
        "pending": Decimal("0"),
        "garage_count": 0,
    }

    for d in sorted(dates, reverse=True):
        s = compute_daily_summary(d)
        rows.append(s)
        totals["wash"] += s["wash_sales_total"]
        totals["lube"] += s["lube_sales_total"]
        totals["material"] += s["material_sales_total"]
        totals["jobcard"] += s["jobcard_sales_total"]
        totals["sales"] += s["total_sales"]
        totals["cash_collected"] += s["cash_collected_total"]
        totals["card_collected"] += s["card_collected_total"]
        totals["bank_collected"] += s["bank_collected_total"]
        totals["cash_expenses"] += s["cash_expenses_total"]
        totals["non_cash_expenses"] += s["non_cash_expenses_total"]
        totals["pending"] += s["pending_credit_total"]
        totals["garage_count"] += s["garage_wash_count"]

    for key in list(totals.keys()):
        if key != "garage_count":
            totals[key] = quantize_money(totals[key])

    return {
        "start_date": start_date,
        "end_date": end_date,
        "rows": rows,
        "totals": totals,
    }
