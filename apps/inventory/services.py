from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.currency import get_currency_decimals, quantize_money

from .models import StockItem, StockMovement, StockMovementType


def adjust_stock(
    stock_item,
    *,
    movement_type,
    quantity,
    reference="",
    note="",
    user=None,
):
    """Apply a restock, sale/use, return, or direct count adjustment atomically."""
    qty = Decimal(str(quantity)).quantize(Decimal("0.001"))
    if movement_type != StockMovementType.ADJUSTMENT and qty <= Decimal("0.000"):
        raise ValidationError("Quantity must be greater than zero.")
    if movement_type == StockMovementType.ADJUSTMENT and qty < Decimal("0.000"):
        raise ValidationError("Adjusted quantity cannot be negative.")

    actor = user if getattr(user, "is_authenticated", False) else None

    with transaction.atomic():
        locked = StockItem.objects.select_for_update().get(
            pk=stock_item.pk, is_active=True
        )
        old_qty = locked.quantity

        if movement_type in (StockMovementType.RESTOCK, StockMovementType.RETURN):
            delta = qty
            new_qty = old_qty + delta
        elif movement_type == StockMovementType.SALE:
            if qty > old_qty:
                raise ValidationError(
                    f"Only {old_qty} {locked.unit} available in stock for {locked.name}."
                )
            delta = -qty
            new_qty = old_qty + delta
        else:
            new_qty = qty
            delta = new_qty - old_qty

        locked.quantity = new_qty
        locked.save(update_fields=["quantity", "updated_at"])

        movement = StockMovement.objects.create(
            stock_item=locked,
            movement_type=movement_type,
            quantity_change=delta,
            balance_after=new_qty,
            reference=(reference or "").strip(),
            note=(note or "").strip(),
            recorded_by=actor,
        )

    return locked, movement


def deduct_stock_for_sale_item(
    *,
    description,
    quantity,
    category="",
    reference="",
    user=None,
):
    """
    Best-effort stock deduction when a matching StockItem is sold on Quick Sale
    or added to an Invoice. Never blocks a sale if no stock item matches; clamps
    quantity at 0 while recording the exact movement delta.
    """
    name = (description or "").strip()
    if not name:
        return None

    qty = Decimal(str(quantity)).quantize(Decimal("0.001"))
    if qty <= Decimal("0"):
        return None

    qs = StockItem.objects.filter(is_active=True, name__iexact=name)
    if category:
        exact_cat = qs.filter(category=category).first()
        candidate = exact_cat or qs.first()
    else:
        candidate = qs.first()

    if candidate is None:
        return None

    actor = user if getattr(user, "is_authenticated", False) else None

    with transaction.atomic():
        locked = StockItem.objects.select_for_update().get(pk=candidate.pk)
        new_qty = max(Decimal("0.000"), locked.quantity - qty)
        delta = new_qty - locked.quantity
        locked.quantity = new_qty
        locked.save(update_fields=["quantity", "updated_at"])

        return StockMovement.objects.create(
            stock_item=locked,
            movement_type=StockMovementType.SALE,
            quantity_change=delta,
            balance_after=new_qty,
            reference=(reference or "").strip(),
            note="Auto-deducted from sale / invoice",
            recorded_by=actor,
        )


def delete_stock_item(stock_item):
    """Soft-delete (archive) a stock item while keeping movement history."""
    stock_item.is_active = False
    stock_item.save(update_fields=["is_active", "updated_at"])
    return stock_item


def build_stock_workbook():
    """Export active stock items and valuation to a clean Excel workbook."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    decimals = get_currency_decimals()
    num_fmt = "0." + ("0" * decimals) if decimals > 0 else "0"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Stock Inventory"

    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    low_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")
    tot_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    headers = [
        "SKU", "Name", "Category", "Unit", "Quantity",
        "Reorder Level", "Status", "Cost Price", "Selling Price",
        "Stock Value", "Supplier",
    ]
    for idx, label in enumerate(headers, start=1):
        c = ws.cell(row=1, column=idx, value=label)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.fill = hdr_fill
        c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center")

    items = StockItem.objects.filter(is_active=True).order_by("category", "name")
    row = 2
    for item in items:
        status = "LOW STOCK" if item.is_low_stock else "OK"
        vals = [
            item.sku,
            item.name,
            item.get_category_display(),
            item.get_unit_display(),
            float(item.quantity),
            float(item.reorder_level),
            status,
            float(quantize_money(item.cost_price)),
            float(quantize_money(item.selling_price)),
            f"=E{row}*H{row}",
            item.supplier_name,
        ]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=row, column=col, value=v)
            c.border = border
            if col in (5, 6):
                c.number_format = "0.000"
            elif col in (8, 9, 10):
                c.number_format = num_fmt
            if item.is_low_stock and col == 7:
                c.fill = low_fill
                c.font = Font(bold=True, color="9F1239")
        row += 1

    end_row = max(2, row - 1)
    ws.cell(row=row, column=1, value="TOTAL").font = Font(bold=True)
    for col in range(1, 12):
        c = ws.cell(row=row, column=col)
        c.fill = tot_fill
        c.border = border
        c.font = Font(bold=True)
    val_cell = ws.cell(row=row, column=10, value=f"=SUM(J2:J{end_row})")
    val_cell.number_format = num_fmt

    widths = [12, 28, 18, 10, 12, 14, 12, 12, 13, 14, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
