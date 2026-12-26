from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.currency import quantize_money

from .models import (
    DailyClosing,
    DailyClosingStatus,
    Expense,
    QuickSalePreset,
    QuickSalePresetType,
)
from .selectors import compute_daily_summary

DEFAULT_PRESETS = [
    # Common wash prices observed in workshop daily sales
    (QuickSalePresetType.WASH, "Small Car Wash", Decimal("1.000"), 1),
    (QuickSalePresetType.WASH, "Standard Wash", Decimal("1.500"), 2),
    (QuickSalePresetType.WASH, "SUV / Saloon Wash", Decimal("2.000"), 3),
    (QuickSalePresetType.WASH, "4x4 / Full Wash", Decimal("2.500"), 4),
    (QuickSalePresetType.WASH, "Underbody / Detail", Decimal("3.000"), 5),
    (QuickSalePresetType.WASH, "Premium Wash", Decimal("4.000"), 6),
    (QuickSalePresetType.WASH, "VIP Full Wash", Decimal("5.000"), 7),
    # Common counter materials
    (QuickSalePresetType.MATERIAL, "Engine Oil (Loose)", Decimal("1.000"), 1),
    (QuickSalePresetType.MATERIAL, "Air Freshener", Decimal("1.000"), 2),
    (QuickSalePresetType.MATERIAL, "Brake Fluid", Decimal("1.500"), 3),
    (QuickSalePresetType.MATERIAL, "Flushing / Rulex", Decimal("1.500"), 4),
    (QuickSalePresetType.MATERIAL, "Dashboard Polish", Decimal("1.000"), 5),
]


def ensure_default_presets():
    """Populate starter QuickSalePreset buttons once if the table is empty."""
    if QuickSalePreset.objects.exists():
        return
    for sale_type, name, price, order in DEFAULT_PRESETS:
        QuickSalePreset.objects.get_or_create(
            sale_type=sale_type,
            name=name,
            defaults={"default_price": price, "sort_order": order},
        )


def assert_day_is_open(target_date):
    closing = DailyClosing.objects.filter(
        closing_date=target_date, is_active=True
    ).first()
    if closing and closing.is_closed:
        raise ValidationError(
            f"{target_date} is closed. Ask a Manager or Admin to reopen the day before editing."
        )


def create_expense(
    *,
    expense_date,
    category,
    description,
    amount,
    payment_method,
    receipt_ref="",
    notes="",
    recorded_by=None,
):
    assert_day_is_open(expense_date)
    amount = quantize_money(amount)
    if amount <= Decimal("0"):
        raise ValidationError("Expense amount must be greater than zero.")

    return Expense.objects.create(
        expense_date=expense_date,
        category=category,
        description=description.strip(),
        amount=amount,
        payment_method=payment_method,
        receipt_ref=(receipt_ref or "").strip(),
        notes=(notes or "").strip(),
        recorded_by=recorded_by if getattr(recorded_by, "is_authenticated", False) else None,
    )


def delete_expense(expense):
    assert_day_is_open(expense.expense_date)
    expense.is_active = False
    expense.save(update_fields=["is_active", "updated_at"])
    return expense


def close_day(
    target_date,
    *,
    opening_cash,
    counted_cash,
    notes="",
    bank_name="NBO",
    bank_balance=None,
    custodian_name="",
    custodian_cash_balance=None,
    closed_by=None,
):
    """Freeze the daily closing snapshot after validating cash count and variance notes."""
    opening_cash = quantize_money(opening_cash)
    counted_cash = quantize_money(counted_cash)
    if counted_cash < Decimal("0"):
        raise ValidationError("Counted cash cannot be negative.")

    with transaction.atomic():
        closing, _ = DailyClosing.objects.select_for_update().get_or_create(
            closing_date=target_date,
            defaults={"opening_cash": opening_cash},
        )
        if closing.is_closed:
            raise ValidationError(f"{target_date} is already closed.")

        summary = compute_daily_summary(target_date, opening_cash=opening_cash)
        variance = quantize_money(counted_cash - summary["expected_cash"])
        clean_notes = (notes or "").strip()

        if variance != Decimal("0") and not clean_notes:
            raise ValidationError(
                "Please add a note explaining the cash short/excess difference before closing."
            )

        closing.opening_cash = opening_cash
        closing.wash_sales_total = summary["wash_sales_total"]
        closing.lube_sales_total = summary["lube_sales_total"]
        closing.material_sales_total = summary["material_sales_total"]
        closing.jobcard_sales_total = summary["jobcard_sales_total"]
        closing.total_sales = summary["total_sales"]
        closing.cash_collected_total = summary["cash_collected_total"]
        closing.card_collected_total = summary["card_collected_total"]
        closing.bank_collected_total = summary["bank_collected_total"]
        closing.other_collected_total = summary["other_collected_total"]
        closing.pending_credit_total = summary["pending_credit_total"]
        closing.garage_wash_count = summary["garage_wash_count"]
        closing.cash_expenses_total = summary["cash_expenses_total"]
        closing.non_cash_expenses_total = summary["non_cash_expenses_total"]
        closing.expected_cash = summary["expected_cash"]
        closing.counted_cash = counted_cash
        closing.cash_variance = variance
        closing.bank_name = (bank_name or "").strip()
        closing.bank_balance = (
            quantize_money(bank_balance) if bank_balance is not None else None
        )
        closing.custodian_name = (custodian_name or "").strip()
        closing.custodian_cash_balance = (
            quantize_money(custodian_cash_balance)
            if custodian_cash_balance is not None
            else None
        )
        closing.notes = clean_notes
        closing.status = DailyClosingStatus.CLOSED
        closing.closed_by = (
            closed_by if getattr(closed_by, "is_authenticated", False) else None
        )
        closing.closed_at = timezone.now()
        closing.save()
        return closing


def reopen_day(closing, *, actor, reason=""):
    """Reopen a closed day (Manager/Admin only) and record audit trail in notes."""
    with transaction.atomic():
        locked = DailyClosing.objects.select_for_update().get(pk=closing.pk, is_active=True)
        if not locked.is_closed:
            raise ValidationError("This day is already open.")

        locked.status = DailyClosingStatus.OPEN
        who = getattr(actor, "username", "manager")
        stamp = timezone.localtime().strftime("%Y-%m-%d %H:%M")
        audit_line = f"[Reopened by {who} at {stamp}] {(reason or '').strip()}".strip()
        locked.notes = f"{locked.notes}\n{audit_line}".strip() if locked.notes else audit_line
        locked.save(update_fields=["status", "notes", "updated_at"])
        return locked
