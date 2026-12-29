import math
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.db.models import Prefetch

from apps.billing.models import (
    Invoice,
    InvoiceItem,
    ItemCategory,
    Payment,
    PaymentMethod,
    PaymentStatus,
    SaleType,
)
from apps.core.currency import get_currency_decimals, get_tax_label

from .models import Expense
from .selectors import compute_daily_summary, get_period_report


def _num_format():
    decimals = get_currency_decimals()
    return "0." + ("0" * decimals) if decimals > 0 else "0"


def _to_float(val):
    if val is None:
        return 0.0
    return float(Decimal(str(val)))


def _make_styles():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    thin_side = Side(style="thin", color="CBD5E1")
    med_side = Side(style="medium", color="1E293B")
    return {
        "thin_side": thin_side,
        "med_side": med_side,
        "cell_border": Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side),
        "total_border": Border(left=thin_side, right=thin_side, top=med_side, bottom=med_side),
        "header_fill": PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid"),
        "sub_fill": PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid"),
        "total_fill": PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
        "warn_fill": PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
        "info_fill": PatternFill(start_color="E0E7FF", end_color="E0E7FF", fill_type="solid"),
        "ok_fill": PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid"),
        "short_fill": PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid"),
        "title_font": Font(bold=True, size=13, color="FFFFFF"),
        "sub_font": Font(bold=True, size=10, color="0F172A"),
        "bold_font": Font(bold=True, size=10),
        "regular_font": Font(size=10),
        "small_font": Font(size=9, color="475569"),
        "center": Alignment(horizontal="center", vertical="center", wrap_text=True),
        "left": Alignment(horizontal="left", vertical="center"),
        "right": Alignment(horizontal="right", vertical="center"),
    }


def _setup_sheet(ws, title_text, subtitle_left, subtitle_right, col_count, styles):
    from openpyxl.utils import get_column_letter

    last_col = get_column_letter(col_count)
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"] = title_text
    ws["A1"].font = styles["title_font"]
    ws["A1"].fill = styles["header_fill"]
    ws["A1"].alignment = styles["center"]
    ws.row_dimensions[1].height = 24

    split_col = max(1, col_count - 2)
    split_letter = get_column_letter(split_col)
    right_start = get_column_letter(min(col_count, split_col + 1))

    if split_col < col_count:
        ws.merge_cells(f"A2:{split_letter}2")
        ws["A2"] = subtitle_left
        ws["A2"].font = styles["sub_font"]
        ws["A2"].fill = styles["sub_fill"]
        ws["A2"].alignment = styles["left"]

        ws.merge_cells(f"{right_start}2:{last_col}2")
        ws[f"{right_start}2"] = subtitle_right
        ws[f"{right_start}2"].font = styles["sub_font"]
        ws[f"{right_start}2"].fill = styles["sub_fill"]
        ws[f"{right_start}2"].alignment = styles["right"]
    else:
        ws.merge_cells(f"A2:{last_col}2")
        ws["A2"] = f"{subtitle_left}  |  {subtitle_right}"
        ws["A2"].font = styles["sub_font"]
        ws["A2"].fill = styles["sub_fill"]
        ws["A2"].alignment = styles["left"]


def _set_col_widths(ws, widths):
    from openpyxl.utils import get_column_letter

    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def _invoice_customer_label(inv):
    if inv.customer_id:
        return inv.customer.full_name
    return inv.vehicle_plate or "Walk-in"


def _invoice_vehicle_plate(inv):
    if inv.vehicle_plate:
        return inv.vehicle_plate
    if inv.job_card_id and inv.job_card.vehicle_id:
        return inv.job_card.vehicle.registration_number
    return ""


def _invoice_vehicle_make(inv):
    if inv.vehicle_make:
        return inv.vehicle_make
    if inv.job_card_id and inv.job_card.vehicle_id:
        v = inv.job_card.vehicle
        return f"{v.make} {v.model}".strip()
    return ""


def _extract_lube_buckets(inv):
    oil_label = filter_label = plug_label = material_label = ""
    oil_amt = filter_amt = plug_amt = material_amt = labour_amt = wash_amt = Decimal("0")
    for item in inv.items.all():
        cat = item.item_category
        if cat == ItemCategory.OIL:
            oil_label = f"{oil_label}, {item.description}".strip(", ")
            oil_amt += item.line_total
        elif cat == ItemCategory.FILTER:
            filter_label = f"{filter_label}, {item.description}".strip(", ")
            filter_amt += item.line_total
        elif cat == ItemCategory.PLUG:
            plug_label = f"{plug_label}, {item.description}".strip(", ")
            plug_amt += item.line_total
        elif cat == ItemCategory.MATERIAL:
            material_label = f"{material_label}, {item.description}".strip(", ")
            material_amt += item.line_total
        elif cat == ItemCategory.WASH:
            wash_amt += item.line_total
        else:
            labour_amt += item.line_total
    return {
        "oil_label": oil_label,
        "oil_amt": oil_amt,
        "filter_label": filter_label,
        "filter_amt": filter_amt,
        "plug_label": plug_label,
        "plug_amt": plug_amt,
        "material_label": material_label,
        "material_amt": material_amt,
        "labour_amt": labour_amt,
        "wash_amt": wash_amt,
    }


def _populate_jobcards_sheet(ws, invoices, workshop_name, title_right, tax_label, num_fmt, styles, include_date=False):
    from openpyxl.utils import get_column_letter

    headers = []
    if include_date:
        headers.append("Date")
    headers.extend([
        "Bill No", "Job No", "Vehicle", "Code", "Make / Model", "Customer",
        "Telephone", "Subtotal", "Discount", tax_label, "Total",
        "Paid", "Balance Due", "Status",
    ])
    col_count = len(headers)
    _setup_sheet(
        ws,
        f"{workshop_name.upper()} - JOB CARD INVOICES",
        "WORKSHOP JOB CARD BILLS",
        title_right,
        col_count,
        styles,
    )
    for idx, label in enumerate(headers, start=1):
        c = ws.cell(row=3, column=idx, value=label)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    offset = 1 if include_date else 0
    sub_col = 8 + offset
    disc_col = 9 + offset
    tax_col = 10 + offset
    tot_col = 11 + offset
    paid_col = 12 + offset
    bal_col = 13 + offset
    money_cols = {sub_col, disc_col, tax_col, tot_col, paid_col, bal_col}

    start_row = 4
    r = start_row
    for inv in invoices:
        row_vals = []
        if include_date:
            row_vals.append(inv.sale_date.strftime("%Y-%m-%d"))
        sc = get_column_letter(sub_col)
        dc = get_column_letter(disc_col)
        tc = get_column_letter(tax_col)
        oc = get_column_letter(tot_col)
        pc = get_column_letter(paid_col)
        row_vals.extend([
            inv.external_bill_no or inv.invoice_number,
            inv.job_card.job_number if inv.job_card_id else "",
            _invoice_vehicle_plate(inv),
            inv.vehicle_plate_code or "",
            _invoice_vehicle_make(inv),
            inv.customer.full_name if inv.customer_id else "",
            inv.display_phone or "",
            _to_float(inv.subtotal),
            _to_float(inv.discount_amount),
            _to_float(inv.tax_amount),
            f"=MAX(0,{sc}{r}-{dc}{r}+{tc}{r})",
            _to_float(inv.amount_paid),
            f"=MAX(0,{oc}{r}-{pc}{r})",
            inv.get_payment_status_display(),
        ])
        for ci, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r, column=ci, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if ci in money_cols:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
        r += 1

    if r == start_row:
        r += 1
    end_row = r - 1

    ws.cell(row=r, column=1, value="TOTAL").font = styles["bold_font"]
    ws.cell(row=r, column=1).border = styles["total_border"]
    ws.cell(row=r, column=1).fill = styles["total_fill"]
    for ci in range(2, col_count + 1):
        cell = ws.cell(row=r, column=ci)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if ci in money_cols:
            cl = get_column_letter(ci)
            cell.value = f"=SUM({cl}{start_row}:{cl}{end_row})"
            cell.number_format = num_fmt
            cell.alignment = styles["right"]

    widths = ([12] if include_date else []) + [14, 15, 13, 7, 18, 20, 14, 12, 11, 11, 12, 12, 12, 13]
    _set_col_widths(ws, widths)
    return {
        "total_row": r,
        "total_cell": f"{get_column_letter(tot_col)}{r}",
        "paid_cell": f"{get_column_letter(paid_col)}{r}",
        "balance_cell": f"{get_column_letter(bal_col)}{r}",
    }


def _populate_payments_sheet(ws, payments, workshop_name, title_right, num_fmt, styles, include_date=True):
    headers = []
    if include_date:
        headers.append("Payment Date")
    headers.extend([
        "Time", "Bill No", "Sale Date", "Prior-Day?", "Sale Type",
        "Customer / Vehicle", "Method", "Reference", "Recorded By", "Amount",
    ])
    col_count = len(headers)
    _setup_sheet(
        ws,
        f"{workshop_name.upper()} - PAYMENTS LEDGER",
        "ALL PAYMENTS RECEIVED",
        title_right,
        col_count,
        styles,
    )
    for idx, label in enumerate(headers, start=1):
        c = ws.cell(row=3, column=idx, value=label)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    offset = 1 if include_date else 0
    prior_col = 4 + offset
    method_col = 7 + offset
    amt_col = 10 + offset

    from openpyxl.utils import get_column_letter

    prior_let = get_column_letter(prior_col)
    method_let = get_column_letter(method_col)
    amt_let = get_column_letter(amt_col)

    start_row = 4
    r = start_row
    for pay in payments:
        inv = pay.invoice
        is_prior = inv.sale_date != pay.payment_date
        cust_veh = _invoice_customer_label(inv)
        plate = _invoice_vehicle_plate(inv)
        if plate and plate not in cust_veh:
            cust_veh = f"{cust_veh} ({plate})"
        row_vals = []
        if include_date:
            row_vals.append(pay.payment_date.strftime("%Y-%m-%d"))
        row_vals.extend([
            pay.paid_at.strftime("%H:%M") if pay.paid_at else "",
            inv.external_bill_no or inv.invoice_number,
            inv.sale_date.strftime("%Y-%m-%d") if inv.sale_date else "",
            "Yes" if is_prior else "No",
            inv.get_sale_type_display(),
            cust_veh,
            pay.get_payment_method_display(),
            pay.reference_number or "",
            pay.recorded_by.get_full_name() or pay.recorded_by.username if pay.recorded_by_id else "",
            _to_float(pay.amount),
        ])
        for ci, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r, column=ci, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if ci == amt_col:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
            elif ci == prior_col and is_prior:
                cell.fill = styles["warn_fill"]
                cell.alignment = styles["center"]
        r += 1

    if r == start_row:
        r += 1
    end_row = r - 1

    ws.cell(row=r, column=1, value="TOTAL COLLECTED").font = styles["bold_font"]
    ws.cell(row=r, column=1).border = styles["total_border"]
    ws.cell(row=r, column=1).fill = styles["total_fill"]
    for ci in range(2, col_count + 1):
        cell = ws.cell(row=r, column=ci)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if ci == amt_col:
            cell.value = f"=SUM({amt_let}{start_row}:{amt_let}{end_row})"
            cell.number_format = num_fmt
            cell.alignment = styles["right"]
    total_row = r

    # Method breakdown block using live SUMIF / SUMIFS
    br = total_row + 2
    ws.merge_cells(f"A{br}:B{br}")
    bh = ws.cell(row=br, column=1, value="PAYMENT METHOD BREAKDOWN")
    bh.font = styles["sub_font"]
    bh.fill = styles["sub_fill"]
    bh.border = styles["cell_border"]
    ws.cell(row=br, column=2).border = styles["cell_border"]
    ws.cell(row=br, column=3, value="Amount").font = styles["sub_font"]
    ws.cell(row=br, column=3).fill = styles["sub_fill"]
    ws.cell(row=br, column=3).border = styles["cell_border"]

    cash_label = PaymentMethod.CASH.label
    card_label = PaymentMethod.CARD.label
    bank_label = PaymentMethod.BANK_TRANSFER.label
    upi_label = PaymentMethod.UPI.label

    breakdown = [
        ("Cash Collected", f'=SUMIF({method_let}{start_row}:{method_let}{end_row},"{cash_label}",{amt_let}{start_row}:{amt_let}{end_row})'),
        ("Card Collected", f'=SUMIF({method_let}{start_row}:{method_let}{end_row},"{card_label}",{amt_let}{start_row}:{amt_let}{end_row})'),
        ("Bank Transfer Collected", f'=SUMIF({method_let}{start_row}:{method_let}{end_row},"{bank_label}",{amt_let}{start_row}:{amt_let}{end_row})'),
        ("UPI / Other Collected", f'=SUMIF({method_let}{start_row}:{method_let}{end_row},"{upi_label}",{amt_let}{start_row}:{amt_let}{end_row})'),
        ("Non-Cash Total", f"=SUM(C{br+2}:C{br+4})"),
        ("Prior-Day Bills Collected (All)", f'=SUMIF({prior_let}{start_row}:{prior_let}{end_row},"Yes",{amt_let}{start_row}:{amt_let}{end_row})'),
        ("Prior-Day Bills Collected (Cash)", f'=SUMIFS({amt_let}{start_row}:{amt_let}{end_row},{prior_let}{start_row}:{prior_let}{end_row},"Yes",{method_let}{start_row}:{method_let}{end_row},"{cash_label}")'),
    ]
    refs = {}
    for idx, (label, formula) in enumerate(breakdown, start=1):
        rr = br + idx
        ws.merge_cells(f"A{rr}:B{rr}")
        lc = ws.cell(row=rr, column=1, value=label)
        vc = ws.cell(row=rr, column=3, value=formula)
        is_sub = label == "Non-Cash Total"
        lc.font = styles["bold_font"] if is_sub else styles["regular_font"]
        vc.font = styles["bold_font"] if is_sub else styles["regular_font"]
        lc.border = styles["total_border"] if is_sub else styles["cell_border"]
        vc.border = styles["total_border"] if is_sub else styles["cell_border"]
        vc.number_format = num_fmt
        vc.alignment = styles["right"]
        if is_sub:
            lc.fill = styles["total_fill"]
            vc.fill = styles["total_fill"]
        refs[label] = f"C{rr}"

    widths = ([13] if include_date else []) + [8, 14, 12, 11, 13, 24, 14, 16, 16, 12]
    _set_col_widths(ws, widths)
    return {
        "total_cell": f"{amt_let}{total_row}",
        "cash_cell": refs["Cash Collected"],
        "card_cell": refs["Card Collected"],
        "bank_cell": refs["Bank Transfer Collected"],
        "other_cell": refs["UPI / Other Collected"],
        "non_cash_cell": refs["Non-Cash Total"],
        "prior_all_cell": refs["Prior-Day Bills Collected (All)"],
        "prior_cash_cell": refs["Prior-Day Bills Collected (Cash)"],
    }


def _populate_pending_credit_sheet(ws, pending_invoices, workshop_name, title_right, num_fmt, styles):
    headers = [
        "Bill No", "Sale Date", "Sale Type", "Customer", "Vehicle",
        "Telephone", "Total", "Paid", "Balance Due", "Status",
    ]
    _setup_sheet(
        ws,
        f"{workshop_name.upper()} - PENDING CREDIT BILLS",
        "UNPAID & PARTIALLY PAID INVOICES",
        title_right,
        len(headers),
        styles,
    )
    for idx, label in enumerate(headers, start=1):
        c = ws.cell(row=3, column=idx, value=label)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    start_row = 4
    r = start_row
    for inv in pending_invoices:
        vals = [
            inv.external_bill_no or inv.invoice_number,
            inv.sale_date.strftime("%Y-%m-%d") if inv.sale_date else "",
            inv.get_sale_type_display(),
            inv.customer.full_name if inv.customer_id else "Walk-in",
            _invoice_vehicle_plate(inv),
            inv.display_phone or "",
            _to_float(inv.total_amount),
            _to_float(inv.amount_paid),
            f"=MAX(0,G{r}-H{r})",
            inv.get_payment_status_display(),
        ]
        for ci, val in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=ci, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if ci in (7, 8, 9):
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
            elif ci == 10:
                cell.fill = styles["warn_fill"]
                cell.alignment = styles["center"]
        r += 1

    if r == start_row:
        r += 1
    end_row = r - 1

    ws.cell(row=r, column=1, value="TOTAL PENDING").font = styles["bold_font"]
    ws.cell(row=r, column=1).border = styles["total_border"]
    ws.cell(row=r, column=1).fill = styles["total_fill"]
    for ci in range(2, len(headers) + 1):
        cell = ws.cell(row=r, column=ci)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if ci in (7, 8, 9):
            from openpyxl.utils import get_column_letter

            cl = get_column_letter(ci)
            cell.value = f"=SUM({cl}{start_row}:{cl}{end_row})"
            cell.number_format = num_fmt
            cell.alignment = styles["right"]

    _set_col_widths(ws, [14, 12, 13, 22, 14, 14, 12, 12, 13, 13])
    return {"total_row": r, "balance_cell": f"I{r}"}


def build_daily_closing_workbook(target_date):
    """
    Generate a complete 5-sheet daily Excel workbook:
      1. Lube           (lube jobs incl. Materials & Discount, plus counter Materials table)
      2. Wash           (ALL wash entries with tags, zero truncation, plus cash closing reconciliation)
      3. Job Cards      (itemized standalone JOB_CARD invoices)
      4. Payments       (every payment received today with method & prior-day breakdown)
      5. Pending Credit (all unpaid / partially-paid invoices)
    """
    import openpyxl
    from openpyxl.utils import get_column_letter

    summary = compute_daily_summary(target_date)
    workshop_name = getattr(settings, "WORKSHOP_NAME", "Car Care Centre")
    tax_label = get_tax_label()
    num_fmt = _num_format()
    styles = _make_styles()

    wb = openpyxl.Workbook()
    month_label = target_date.strftime("%B %Y").upper()
    date_label = target_date.strftime("%d - %m - %Y")

    # ------------------------------------------------------------------
    # Sheet 1: Lube & Materials
    # ------------------------------------------------------------------
    ws_lube = wb.active
    ws_lube.title = "Lube"
    lube_headers = [
        "B.No", "Veh No", "Code", "Veh Make", "Customer", "Telephone",
        "Eng Oil", "Amount", "Filter", "Amount", "Plug", "Amount",
        "Materials", "Labour", "Discount", tax_label, "LUBE TOTAL",
        "Wash", "Combined Total",
    ]
    _setup_sheet(
        ws_lube,
        f"{workshop_name.upper()} - DAILY SALES REPORT - LUBE SECTION - {month_label}",
        "VEHICLE SERVICE - LUBE SALES REPORT",
        f"DATE: {date_label}",
        len(lube_headers),
        styles,
    )
    for idx, label in enumerate(lube_headers, start=1):
        c = ws_lube.cell(row=3, column=idx, value=label)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    lube_start_row = 4
    row_num = lube_start_row
    money_lube_cols = {8, 10, 12, 13, 14, 15, 16, 17, 18, 19}

    for inv in summary["lube_invoices"]:
        b = _extract_lube_buckets(inv)
        values = [
            inv.external_bill_no or inv.invoice_number,
            _invoice_vehicle_plate(inv),
            inv.vehicle_plate_code or "",
            _invoice_vehicle_make(inv),
            inv.customer.full_name if inv.customer_id else "",
            inv.display_phone or "",
            b["oil_label"], _to_float(b["oil_amt"]),
            b["filter_label"], _to_float(b["filter_amt"]),
            b["plug_label"], _to_float(b["plug_amt"]),
            _to_float(b["material_amt"]),
            _to_float(b["labour_amt"]),
            _to_float(inv.discount_amount),
            _to_float(inv.tax_amount),
            f"=MAX(0,H{row_num}+J{row_num}+L{row_num}+M{row_num}+N{row_num}-O{row_num}+P{row_num})",
            _to_float(b["wash_amt"]),
            f"=Q{row_num}+R{row_num}",
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws_lube.cell(row=row_num, column=col_idx, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if col_idx in money_lube_cols:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
        row_num += 1

    if row_num == lube_start_row:
        row_num += 1
    lube_end_row = row_num - 1

    ws_lube.cell(row=row_num, column=1, value="TOTAL").font = styles["bold_font"]
    ws_lube.cell(row=row_num, column=1).border = styles["total_border"]
    ws_lube.cell(row=row_num, column=1).fill = styles["total_fill"]
    for col_idx in range(2, len(lube_headers) + 1):
        cell = ws_lube.cell(row=row_num, column=col_idx)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if col_idx in money_lube_cols:
            cl = get_column_letter(col_idx)
            cell.value = f"=SUM({cl}{lube_start_row}:{cl}{lube_end_row})"
            cell.number_format = num_fmt
            cell.alignment = styles["right"]
    lube_total_row = row_num

    # Standalone Materials / Counter Sales table
    mat_header_row = lube_total_row + 2
    ws_lube.merge_cells(f"A{mat_header_row}:F{mat_header_row}")
    mh = ws_lube.cell(row=mat_header_row, column=1, value="MATERIALS / COUNTER SALES")
    mh.font = styles["sub_font"]
    mh.fill = styles["sub_fill"]
    mh.border = styles["cell_border"]
    for ci in range(2, 7):
        ws_lube.cell(row=mat_header_row, column=ci).border = styles["cell_border"]

    for idx, label in enumerate(["Bill No", "Customer", "Item", "Qty", "Rate", "Amount"], start=1):
        c = ws_lube.cell(row=mat_header_row + 1, column=idx, value=label)
        c.font = styles["bold_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    mat_start = mat_header_row + 2
    mat_row = mat_start
    for inv, item in summary["material_lines"]:
        ws_lube.cell(row=mat_row, column=1, value=inv.external_bill_no or inv.invoice_number).border = styles["cell_border"]
        ws_lube.cell(row=mat_row, column=2, value=_invoice_customer_label(inv)).border = styles["cell_border"]
        ws_lube.cell(row=mat_row, column=3, value=item.description).border = styles["cell_border"]
        qc = ws_lube.cell(row=mat_row, column=4, value=_to_float(item.quantity))
        qc.border = styles["cell_border"]
        qc.number_format = "0.00"
        qc.alignment = styles["right"]
        rc = ws_lube.cell(row=mat_row, column=5, value=_to_float(item.unit_price))
        rc.border = styles["cell_border"]
        rc.number_format = num_fmt
        rc.alignment = styles["right"]
        ac = ws_lube.cell(row=mat_row, column=6, value=f"=D{mat_row}*E{mat_row}")
        ac.border = styles["cell_border"]
        ac.number_format = num_fmt
        ac.alignment = styles["right"]
        mat_row += 1
    if mat_row == mat_start:
        mat_row += 1
    mat_end = mat_row - 1

    # Subtotal, Discount, Tax, Net Total for Materials
    mat_sub_row = mat_row
    ws_lube.merge_cells(f"A{mat_sub_row}:E{mat_sub_row}")
    ws_lube.cell(row=mat_sub_row, column=1, value="Materials Subtotal").font = styles["regular_font"]
    for ci in range(1, 6):
        ws_lube.cell(row=mat_sub_row, column=ci).border = styles["cell_border"]
    ms_val = ws_lube.cell(row=mat_sub_row, column=6, value=f"=SUM(F{mat_start}:F{mat_end})")
    ms_val.border = styles["cell_border"]
    ms_val.number_format = num_fmt
    ms_val.alignment = styles["right"]

    mat_disc_row = mat_sub_row + 1
    ws_lube.merge_cells(f"A{mat_disc_row}:E{mat_disc_row}")
    ws_lube.cell(row=mat_disc_row, column=1, value="Less: Materials Discount").font = styles["regular_font"]
    for ci in range(1, 6):
        ws_lube.cell(row=mat_disc_row, column=ci).border = styles["cell_border"]
    md_val = ws_lube.cell(row=mat_disc_row, column=6, value=_to_float(summary["material_discount_total"]))
    md_val.border = styles["cell_border"]
    md_val.number_format = num_fmt
    md_val.alignment = styles["right"]

    mat_tax_row = mat_disc_row + 1
    ws_lube.merge_cells(f"A{mat_tax_row}:E{mat_tax_row}")
    ws_lube.cell(row=mat_tax_row, column=1, value=f"Add: Materials {tax_label}").font = styles["regular_font"]
    for ci in range(1, 6):
        ws_lube.cell(row=mat_tax_row, column=ci).border = styles["cell_border"]
    mt_val = ws_lube.cell(row=mat_tax_row, column=6, value=_to_float(summary["material_tax_total"]))
    mt_val.border = styles["cell_border"]
    mt_val.number_format = num_fmt
    mt_val.alignment = styles["right"]

    mat_net_row = mat_tax_row + 1
    ws_lube.merge_cells(f"A{mat_net_row}:E{mat_net_row}")
    ws_lube.cell(row=mat_net_row, column=1, value="MATERIALS TOTAL").font = styles["bold_font"]
    for ci in range(1, 6):
        c = ws_lube.cell(row=mat_net_row, column=ci)
        c.border = styles["total_border"]
        c.fill = styles["total_fill"]
    mat_total_cell = ws_lube.cell(
        row=mat_net_row,
        column=6,
        value=f"=MAX(0,F{mat_sub_row}-F{mat_disc_row}+F{mat_tax_row})",
    )
    mat_total_cell.font = styles["bold_font"]
    mat_total_cell.fill = styles["total_fill"]
    mat_total_cell.border = styles["total_border"]
    mat_total_cell.number_format = num_fmt
    mat_total_cell.alignment = styles["right"]

    # Summary block on Lube sheet
    sum_row = mat_header_row
    ws_lube.merge_cells(f"O{sum_row}:Q{sum_row}")
    ws_lube.cell(row=sum_row, column=15, value="SUMMARY").font = styles["sub_font"]
    for ci in (15, 16, 17):
        cc = ws_lube.cell(row=sum_row, column=ci)
        cc.fill = styles["sub_fill"]
        cc.border = styles["cell_border"]

    summary_lines = [
        ("Lube Jobs Total", f"=Q{lube_total_row}"),
        ("Materials Sales Total", f"=F{mat_net_row}"),
        ("LUBE SECTION TOTAL", f"=Q{sum_row+1}+Q{sum_row+2}"),
    ]
    for offset, (label, formula) in enumerate(summary_lines, start=1):
        ws_lube.merge_cells(f"O{sum_row+offset}:P{sum_row+offset}")
        lc = ws_lube.cell(row=sum_row + offset, column=15, value=label)
        vc = ws_lube.cell(row=sum_row + offset, column=17, value=formula)
        is_tot = offset == 3
        lc.font = styles["bold_font"] if is_tot else styles["regular_font"]
        vc.font = styles["bold_font"] if is_tot else styles["regular_font"]
        lc.border = styles["total_border"] if is_tot else styles["cell_border"]
        ws_lube.cell(row=sum_row + offset, column=16).border = styles["total_border"] if is_tot else styles["cell_border"]
        vc.border = styles["total_border"] if is_tot else styles["cell_border"]
        vc.number_format = num_fmt
        vc.alignment = styles["right"]
        if is_tot:
            lc.fill = styles["total_fill"]
            ws_lube.cell(row=sum_row + offset, column=16).fill = styles["total_fill"]
            vc.fill = styles["total_fill"]
    lube_grand_ref = f"Lube!Q{sum_row+3}"

    _set_col_widths(
        ws_lube,
        [12, 11, 7, 14, 18, 13, 16, 10, 14, 10, 11, 10, 11, 10, 10, 10, 12, 10, 14],
    )

    # Create companion sheets first so Wash Closing formulas can reference exact cells!
    ws_jc = wb.create_sheet("Job Cards")
    jc_refs = _populate_jobcards_sheet(
        ws_jc, summary["jobcard_invoices"], workshop_name, f"DATE: {date_label}", tax_label, num_fmt, styles, include_date=False
    )

    ws_pay = wb.create_sheet("Payments")
    pay_refs = _populate_payments_sheet(
        ws_pay, summary["day_payments"], workshop_name, f"DATE: {date_label}", num_fmt, styles, include_date=False
    )

    ws_pend = wb.create_sheet("Pending Credit")
    pend_refs = _populate_pending_credit_sheet(
        ws_pend, summary["pending_invoices"], workshop_name, f"DATE: {date_label}", num_fmt, styles
    )

    # ------------------------------------------------------------------
    # Sheet 2: Wash & Daily Cash Closing (placed right after Lube!)
    # ------------------------------------------------------------------
    ws_wash = wb.create_sheet("Wash", index=1)
    wash_entries = []
    for inv in summary["wash_invoices"]:
        tag = "pending" if inv.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PARTIAL) else ""
        wash_entries.append((inv.external_bill_no or inv.invoice_number, _to_float(inv.total_amount), tag))
    for inv in summary["lube_invoices"]:
        wash_addon = sum(
            (item.line_total for item in inv.items.all() if item.item_category == ItemCategory.WASH),
            Decimal("0"),
        )
        if wash_addon > 0:
            wash_entries.append((inv.external_bill_no or inv.invoice_number, _to_float(wash_addon), "Lube+Wash"))
        else:
            wash_entries.append((inv.external_bill_no or inv.invoice_number, "Lube", "Lube only"))
    for inv in summary["garage_washes"]:
        wash_entries.append((inv.external_bill_no or inv.invoice_number, "garage", "Internal"))

    # Dynamic 5-group grid: (Bill, Amount, Note) => 15 cols, NO 200-item truncation!
    GROUPS = 5
    rows_per_col = max(40, math.ceil(len(wash_entries) / GROUPS)) if wash_entries else 40
    _setup_sheet(
        ws_wash,
        f"{workshop_name.upper()} - DAILY SALES & CASH CLOSING - {month_label}",
        f"VEHICLE WASH - BILL LIST ({len(wash_entries)} entries)",
        date_label,
        GROUPS * 3,
        styles,
    )

    for grp in range(GROUPS):
        bc = grp * 3 + 1
        for offset_col, label in enumerate(("Bill", "Amount", "Note")):
            hc = ws_wash.cell(row=3, column=bc + offset_col, value=label)
            hc.font = styles["sub_font"]
            hc.fill = styles["total_fill"]
            hc.border = styles["cell_border"]
            hc.alignment = styles["center"]

    max_row_used = 4
    for idx, (bill_no, amt, note) in enumerate(wash_entries):
        grp = idx // rows_per_col
        offset = idx % rows_per_col
        r = 4 + offset
        max_row_used = max(max_row_used, r)
        bc = grp * 3 + 1
        ac = bc + 1
        nc = bc + 2
        cb = ws_wash.cell(row=r, column=bc, value=bill_no)
        ca = ws_wash.cell(row=r, column=ac, value=amt)
        cn = ws_wash.cell(row=r, column=nc, value=note)
        cb.border = styles["cell_border"]
        ca.border = styles["cell_border"]
        cn.border = styles["cell_border"]
        cn.font = styles["small_font"]
        cn.alignment = styles["center"]
        if isinstance(amt, (int, float)):
            ca.number_format = num_fmt
            ca.alignment = styles["right"]
            if note == "pending":
                ca.fill = styles["warn_fill"]
                cn.fill = styles["warn_fill"]
            elif note == "Lube+Wash":
                cn.fill = styles["info_fill"]
        else:
            ca.alignment = styles["center"]
            fill = styles["total_fill"] if note == "Internal" else styles["warn_fill"]
            ca.fill = fill
            cn.fill = fill

    # Per-column subtotals
    sum_r = max_row_used + 1
    amt_cols = []
    for grp in range(GROUPS):
        bc = grp * 3 + 1
        ac = bc + 1
        nc = bc + 2
        cl = get_column_letter(ac)
        amt_cols.append(f"{cl}{sum_r}")
        lc = ws_wash.cell(row=sum_r, column=bc, value="Sub")
        tc = ws_wash.cell(row=sum_r, column=ac, value=f"=SUM({cl}4:{cl}{max_row_used})")
        ec = ws_wash.cell(row=sum_r, column=nc, value="")
        for cell in (lc, tc, ec):
            cell.font = styles["bold_font"]
            cell.fill = styles["total_fill"]
            cell.border = styles["total_border"]
        tc.number_format = num_fmt
        tc.alignment = styles["right"]

    wt_label_row = sum_r + 1
    ws_wash.cell(row=wt_label_row, column=1, value="WASH TOTAL").font = styles["bold_font"]
    ws_wash.cell(row=wt_label_row, column=1).border = styles["total_border"]
    ws_wash.cell(row=wt_label_row, column=1).fill = styles["total_fill"]
    wash_total_cell = ws_wash.cell(row=wt_label_row, column=2, value=f"=SUM({','.join(amt_cols)})")
    wash_total_cell.font = styles["bold_font"]
    wash_total_cell.fill = styles["total_fill"]
    wash_total_cell.border = styles["total_border"]
    wash_total_cell.number_format = num_fmt
    wash_total_cell.alignment = styles["right"]
    ws_wash.cell(row=wt_label_row, column=3, value=f"{len(wash_entries)} bills").font = styles["small_font"]
    ws_wash.cell(row=wt_label_row, column=3).border = styles["total_border"]
    ws_wash.cell(row=wt_label_row, column=3).fill = styles["total_fill"]
    wash_total_ref = f"B{wt_label_row}"

    # Daily Closing Reconciliation Block (live cross-sheet formulas)
    cr = wt_label_row + 2
    ws_wash.merge_cells(f"A{cr}:C{cr}")
    ch = ws_wash.cell(row=cr, column=1, value="DAILY CASH CLOSING SUMMARY")
    ch.font = styles["title_font"]
    ch.fill = styles["header_fill"]
    ws_wash.cell(row=cr, column=4).fill = styles["header_fill"]

    closing_obj = summary["closing"]
    counted_val = (
        _to_float(closing_obj.counted_cash)
        if closing_obj and closing_obj.counted_cash is not None
        else 0.0
    )

    # Itemized Expenses beside Closing block
    exp_start_row = cr + 2
    ws_wash.merge_cells(f"F{cr}:J{cr}")
    eh = ws_wash.cell(row=cr, column=6, value="ITEMIZED EXPENSES")
    eh.font = styles["title_font"]
    eh.fill = styles["header_fill"]
    for idx, label in enumerate(["Category", "Description", "Method", "Receipt", "Amount"], start=6):
        hc = ws_wash.cell(row=cr + 1, column=idx, value=label)
        hc.font = styles["bold_font"]
        hc.fill = styles["total_fill"]
        hc.border = styles["cell_border"]
        hc.alignment = styles["center"]

    er = exp_start_row
    for exp in summary["expenses"]:
        ws_wash.cell(row=er, column=6, value=exp.get_category_display()).border = styles["cell_border"]
        ws_wash.cell(row=er, column=7, value=exp.description).border = styles["cell_border"]
        ws_wash.cell(row=er, column=8, value=exp.get_payment_method_display()).border = styles["cell_border"]
        ws_wash.cell(row=er, column=9, value=exp.receipt_ref or "").border = styles["cell_border"]
        ec = ws_wash.cell(row=er, column=10, value=_to_float(exp.amount))
        ec.border = styles["cell_border"]
        ec.number_format = num_fmt
        ec.alignment = styles["right"]
        er += 1
    if er == exp_start_row:
        er += 1
    exp_end_row = er - 1

    cash_label = PaymentMethod.CASH.label
    ws_wash.merge_cells(f"F{er}:I{er}")
    ws_wash.cell(row=er, column=6, value="CASH EXPENSES").font = styles["bold_font"]
    for ci in range(6, 10):
        ws_wash.cell(row=er, column=ci).border = styles["total_border"]
        ws_wash.cell(row=er, column=ci).fill = styles["total_fill"]
    cash_exp_cell = ws_wash.cell(
        row=er,
        column=10,
        value=f'=SUMIF(H{exp_start_row}:H{exp_end_row},"{cash_label}",J{exp_start_row}:J{exp_end_row})',
    )
    cash_exp_cell.font = styles["bold_font"]
    cash_exp_cell.fill = styles["total_fill"]
    cash_exp_cell.border = styles["total_border"]
    cash_exp_cell.number_format = num_fmt
    cash_exp_cell.alignment = styles["right"]
    cash_exp_ref = f"J{er}"

    non_cash_exp_r = er + 1
    ws_wash.merge_cells(f"F{non_cash_exp_r}:I{non_cash_exp_r}")
    ws_wash.cell(row=non_cash_exp_r, column=6, value="NON-CASH EXPENSES").font = styles["regular_font"]
    for ci in range(6, 10):
        ws_wash.cell(row=non_cash_exp_r, column=ci).border = styles["cell_border"]
    non_cash_exp_cell = ws_wash.cell(
        row=non_cash_exp_r,
        column=10,
        value=f"=SUM(J{exp_start_row}:J{exp_end_row})-{cash_exp_ref}",
    )
    non_cash_exp_cell.border = styles["cell_border"]
    non_cash_exp_cell.number_format = num_fmt
    non_cash_exp_cell.alignment = styles["right"]

    total_exp_r = non_cash_exp_r + 1
    ws_wash.merge_cells(f"F{total_exp_r}:I{total_exp_r}")
    ws_wash.cell(row=total_exp_r, column=6, value="TOTAL EXPENSES").font = styles["bold_font"]
    for ci in range(6, 10):
        ws_wash.cell(row=total_exp_r, column=ci).border = styles["total_border"]
        ws_wash.cell(row=total_exp_r, column=ci).fill = styles["total_fill"]
    total_exp_cell = ws_wash.cell(
        row=total_exp_r,
        column=10,
        value=f"=SUM(J{exp_start_row}:J{exp_end_row})",
    )
    total_exp_cell.font = styles["bold_font"]
    total_exp_cell.fill = styles["total_fill"]
    total_exp_cell.border = styles["total_border"]
    total_exp_cell.number_format = num_fmt
    total_exp_cell.alignment = styles["right"]

    closing_rows = [
        ("Opening Cash Balance", _to_float(summary["opening_cash"]), False, None),
        ("Wash Sales", f"={wash_total_ref}", False, None),
        ("Lube & Materials Sales", f"={lube_grand_ref}", False, None),
        ("Job Card Sales", f"='Job Cards'!{jc_refs['total_cell']}", False, None),
        ("TOTAL SALES", f"=SUM(D{cr+2}:D{cr+4})", True, styles["total_fill"]),
        ("Info: Card / Bank / Other Paid", f"=Payments!{pay_refs['non_cash_cell']}", False, None),
        ("Info: Pending (Unpaid) Credit", f"='Pending Credit'!{pend_refs['balance_cell']}", False, None),
        ("Info: Prior-Day Bills Paid (Cash)", f"=Payments!{pay_refs['prior_cash_cell']}", False, None),
        ("Actual Cash Collected Today", f"=Payments!{pay_refs['cash_cell']}", True, None),
        ("Less: Cash Expenses", f"={cash_exp_ref}", False, None),
        ("EXPECTED CASH IN DRAWER", f"=D{cr+1}+D{cr+9}-D{cr+10}", True, styles["total_fill"]),
        ("COUNTED CASH", counted_val, True, None),
        (
            "VARIANCE (Excess + / Short -)",
            f"=D{cr+12}-D{cr+11}",
            True,
            styles["ok_fill"] if (closing_obj and closing_obj.cash_variance == 0) else styles["short_fill"],
        ),
    ]
    for idx, (label, val, is_bold, fill) in enumerate(closing_rows, start=1):
        rr = cr + idx
        ws_wash.merge_cells(f"A{rr}:C{rr}")
        lc = ws_wash.cell(row=rr, column=1, value=label)
        vc = ws_wash.cell(row=rr, column=4, value=val)
        lc.font = styles["bold_font"] if is_bold else styles["regular_font"]
        vc.font = styles["bold_font"] if is_bold else styles["regular_font"]
        lc.border = styles["total_border"] if is_bold else styles["cell_border"]
        ws_wash.cell(row=rr, column=2).border = styles["total_border"] if is_bold else styles["cell_border"]
        ws_wash.cell(row=rr, column=3).border = styles["total_border"] if is_bold else styles["cell_border"]
        vc.border = styles["total_border"] if is_bold else styles["cell_border"]
        vc.number_format = num_fmt
        vc.alignment = styles["right"]
        if fill:
            for ci in range(1, 5):
                ws_wash.cell(row=rr, column=ci).fill = fill

    note_row = cr + len(closing_rows) + 2
    if closing_obj:
        if closing_obj.bank_balance is not None:
            ws_wash.cell(
                row=note_row,
                column=1,
                value=f"Balance in {closing_obj.bank_name or 'Bank'}: {closing_obj.bank_balance}",
            ).font = styles["regular_font"]
            note_row += 1
        if closing_obj.custodian_cash_balance is not None:
            ws_wash.cell(
                row=note_row,
                column=1,
                value=f"Cash in Hand ({closing_obj.custodian_name or 'Custodian'}): {closing_obj.custodian_cash_balance}",
            ).font = styles["regular_font"]
            note_row += 1
        if closing_obj.notes:
            ws_wash.cell(row=note_row, column=1, value=f"Notes: {closing_obj.notes}").font = styles["regular_font"]

    _set_col_widths(
        ws_wash,
        [11, 10, 10, 12, 10, 14, 18, 12, 12, 11, 11, 10, 11, 10, 10],
    )

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output


def build_period_report_workbook(start_date, end_date, label="Period Report"):
    """
    Generate a comprehensive multi-sheet Excel report for Daily / Weekly / Monthly / Custom ranges.
    """
    import openpyxl
    from openpyxl.utils import get_column_letter

    report = get_period_report(start_date, end_date)
    workshop_name = getattr(settings, "WORKSHOP_NAME", "Car Care Centre")
    tax_label = get_tax_label()
    num_fmt = _num_format()
    styles = _make_styles()
    range_label = f"{start_date.strftime('%d %b %Y')} — {end_date.strftime('%d %b %Y')}"

    all_invoices = list(
        Invoice.objects.filter(is_active=True, sale_date__range=(start_date, end_date))
        .exclude(payment_status=PaymentStatus.VOID)
        .select_related("customer", "job_card", "job_card__vehicle")
        .prefetch_related(
            Prefetch("items", queryset=InvoiceItem.objects.filter(is_active=True).order_by("created_at")),
        )
        .order_by("sale_date", "external_bill_no", "created_at")
    )
    revenue_invoices = [inv for inv in all_invoices if not inv.is_internal_garage]
    garage_washes = [inv for inv in all_invoices if inv.is_internal_garage]
    lube_invoices = [inv for inv in revenue_invoices if inv.sale_type == SaleType.LUBE]
    wash_invoices = [inv for inv in revenue_invoices if inv.sale_type == SaleType.WASH]
    material_invoices = [inv for inv in revenue_invoices if inv.sale_type == SaleType.MATERIAL]
    jobcard_invoices = [inv for inv in revenue_invoices if inv.sale_type == SaleType.JOB_CARD]
    pending_invoices = [
        inv for inv in revenue_invoices if inv.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PARTIAL)
    ]

    all_payments = list(
        Payment.objects.filter(
            is_active=True,
            payment_date__range=(start_date, end_date),
            invoice__is_active=True,
        )
        .exclude(invoice__payment_status=PaymentStatus.VOID)
        .select_related("invoice", "invoice__customer", "invoice__job_card", "invoice__job_card__vehicle", "recorded_by")
        .order_by("payment_date", "paid_at")
    )
    all_expenses = list(
        Expense.objects.filter(is_active=True, expense_date__range=(start_date, end_date))
        .select_related("recorded_by")
        .order_by("expense_date", "created_at")
    )

    wb = openpyxl.Workbook()

    # Sheet 1: Summary (created now, populated after Daily Breakdown refs known)
    ws_sum = wb.active
    ws_sum.title = "Summary"

    # Sheet 2: Daily Breakdown
    ws_daily = wb.create_sheet("Daily Breakdown")
    daily_headers = [
        "Date", "Wash Sales", "Lube Sales", "Material Sales", "Job Card Sales",
        "Total Sales", "Discounts", tax_label, "Cash Collected", "Card Collected",
        "Bank Collected", "Other Collected", "Cash Expenses", "Non-Cash Expenses",
        "Pending Credit", "Garage Washes", "Closing Status",
    ]
    _setup_sheet(
        ws_daily,
        f"{workshop_name.upper()} - {label.upper()} - DAILY BREAKDOWN",
        range_label,
        f"{len(report['rows'])} active day(s)",
        len(daily_headers),
        styles,
    )
    for idx, h in enumerate(daily_headers, start=1):
        c = ws_daily.cell(row=3, column=idx, value=h)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]

    d_start = 4
    dr = d_start
    for row_data in sorted(report["rows"], key=lambda x: x["date"]):
        closing_obj = row_data["closing"]
        status_text = closing_obj.get_status_display() if closing_obj else "Open"
        vals = [
            row_data["date"].strftime("%Y-%m-%d"),
            _to_float(row_data["wash_sales_total"]),
            _to_float(row_data["lube_sales_total"]),
            _to_float(row_data["material_sales_total"]),
            _to_float(row_data["jobcard_sales_total"]),
            f"=SUM(B{dr}:E{dr})",
            _to_float(row_data["discount_total"]),
            _to_float(row_data["tax_total"]),
            _to_float(row_data["cash_collected_total"]),
            _to_float(row_data["card_collected_total"]),
            _to_float(row_data["bank_collected_total"]),
            _to_float(row_data["other_collected_total"]),
            _to_float(row_data["cash_expenses_total"]),
            _to_float(row_data["non_cash_expenses_total"]),
            _to_float(row_data["pending_credit_total"]),
            int(row_data["garage_wash_count"]),
            status_text,
        ]
        for ci, val in enumerate(vals, start=1):
            cell = ws_daily.cell(row=dr, column=ci, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if 2 <= ci <= 15:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
            elif ci == 16:
                cell.alignment = styles["center"]
        dr += 1
    if dr == d_start:
        dr += 1
    d_end = dr - 1
    ws_daily.cell(row=dr, column=1, value="TOTAL").font = styles["bold_font"]
    ws_daily.cell(row=dr, column=1).border = styles["total_border"]
    ws_daily.cell(row=dr, column=1).fill = styles["total_fill"]
    for ci in range(2, len(daily_headers) + 1):
        cell = ws_daily.cell(row=dr, column=ci)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if 2 <= ci <= 16:
            cl = get_column_letter(ci)
            cell.value = f"=SUM({cl}{d_start}:{cl}{d_end})"
            if ci <= 15:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
            else:
                cell.alignment = styles["center"]
    d_tot = dr
    _set_col_widths(ws_daily, [12, 12, 12, 13, 13, 13, 11, 10, 13, 13, 13, 13, 13, 14, 13, 12, 13])

    # Sheet 3: Lube Sales
    ws_lube = wb.create_sheet("Lube Sales")
    lube_headers = [
        "Date", "Bill No", "Veh No", "Code", "Make", "Customer", "Phone",
        "Oil", "Filter", "Plug", "Materials", "Labour", "Discount", tax_label,
        "Lube Total", "Wash Add-on", "Combined",
    ]
    _setup_sheet(ws_lube, f"{workshop_name.upper()} - LUBE SALES", range_label, f"{len(lube_invoices)} bills", len(lube_headers), styles)
    for idx, h in enumerate(lube_headers, start=1):
        c = ws_lube.cell(row=3, column=idx, value=h)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]
    lr = 4
    for inv in lube_invoices:
        b = _extract_lube_buckets(inv)
        vals = [
            inv.sale_date.strftime("%Y-%m-%d"),
            inv.external_bill_no or inv.invoice_number,
            _invoice_vehicle_plate(inv),
            inv.vehicle_plate_code or "",
            _invoice_vehicle_make(inv),
            inv.customer.full_name if inv.customer_id else "",
            inv.display_phone or "",
            _to_float(b["oil_amt"]),
            _to_float(b["filter_amt"]),
            _to_float(b["plug_amt"]),
            _to_float(b["material_amt"]),
            _to_float(b["labour_amt"]),
            _to_float(inv.discount_amount),
            _to_float(inv.tax_amount),
            f"=MAX(0,H{lr}+I{lr}+J{lr}+K{lr}+L{lr}-M{lr}+N{lr})",
            _to_float(b["wash_amt"]),
            f"=O{lr}+P{lr}",
        ]
        for ci, val in enumerate(vals, start=1):
            cell = ws_lube.cell(row=lr, column=ci, value=val)
            cell.font = styles["regular_font"]
            cell.border = styles["cell_border"]
            if ci >= 8:
                cell.number_format = num_fmt
                cell.alignment = styles["right"]
        lr += 1
    if lr == 4:
        lr += 1
    ws_lube.cell(row=lr, column=1, value="TOTAL").font = styles["bold_font"]
    ws_lube.cell(row=lr, column=1).border = styles["total_border"]
    ws_lube.cell(row=lr, column=1).fill = styles["total_fill"]
    for ci in range(2, len(lube_headers) + 1):
        cell = ws_lube.cell(row=lr, column=ci)
        cell.border = styles["total_border"]
        cell.fill = styles["total_fill"]
        cell.font = styles["bold_font"]
        if ci >= 8:
            cl = get_column_letter(ci)
            cell.value = f"=SUM({cl}4:{cl}{lr-1})"
            cell.number_format = num_fmt
            cell.alignment = styles["right"]
    _set_col_widths(ws_lube, [12, 13, 12, 7, 14, 18, 13, 10, 10, 10, 10, 10, 10, 10, 12, 11, 12])

    # Sheet 4: Wash Sales
    ws_wash = wb.create_sheet("Wash Sales")
    wash_headers = ["Date", "Bill No", "Source / Type", "Customer / Vehicle", "Status", "Amount"]
    _setup_sheet(ws_wash, f"{workshop_name.upper()} - WASH SALES", range_label, "Standalone + Lube Add-ons + Internal", len(wash_headers), styles)
    for idx, h in enumerate(wash_headers, start=1):
        c = ws_wash.cell(row=3, column=idx, value=h)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]
    wr = 4
    for inv in wash_invoices:
        ws_wash.cell(row=wr, column=1, value=inv.sale_date.strftime("%Y-%m-%d")).border = styles["cell_border"]
        ws_wash.cell(row=wr, column=2, value=inv.external_bill_no or inv.invoice_number).border = styles["cell_border"]
        ws_wash.cell(row=wr, column=3, value="Wash Bill").border = styles["cell_border"]
        ws_wash.cell(row=wr, column=4, value=_invoice_customer_label(inv)).border = styles["cell_border"]
        sc = ws_wash.cell(row=wr, column=5, value=inv.get_payment_status_display())
        sc.border = styles["cell_border"]
        if inv.payment_status in (PaymentStatus.UNPAID, PaymentStatus.PARTIAL):
            sc.fill = styles["warn_fill"]
        ac = ws_wash.cell(row=wr, column=6, value=_to_float(inv.total_amount))
        ac.border = styles["cell_border"]
        ac.number_format = num_fmt
        ac.alignment = styles["right"]
        wr += 1
    for inv in lube_invoices:
        addon = sum((item.line_total for item in inv.items.all() if item.item_category == ItemCategory.WASH), Decimal("0"))
        if addon > 0:
            ws_wash.cell(row=wr, column=1, value=inv.sale_date.strftime("%Y-%m-%d")).border = styles["cell_border"]
            ws_wash.cell(row=wr, column=2, value=inv.external_bill_no or inv.invoice_number).border = styles["cell_border"]
            ws_wash.cell(row=wr, column=3, value="Lube+Wash Add-on").border = styles["cell_border"]
            ws_wash.cell(row=wr, column=4, value=_invoice_customer_label(inv)).border = styles["cell_border"]
            ws_wash.cell(row=wr, column=5, value=inv.get_payment_status_display()).border = styles["cell_border"]
            ac = ws_wash.cell(row=wr, column=6, value=_to_float(addon))
            ac.border = styles["cell_border"]
            ac.number_format = num_fmt
            ac.alignment = styles["right"]
            wr += 1
    for inv in garage_washes:
        ws_wash.cell(row=wr, column=1, value=inv.sale_date.strftime("%Y-%m-%d")).border = styles["cell_border"]
        ws_wash.cell(row=wr, column=2, value=inv.external_bill_no or inv.invoice_number).border = styles["cell_border"]
        ws_wash.cell(row=wr, column=3, value="Internal Garage").border = styles["cell_border"]
        ws_wash.cell(row=wr, column=4, value=inv.notes or "Internal").border = styles["cell_border"]
        sc = ws_wash.cell(row=wr, column=5, value="Internal")
        sc.border = styles["cell_border"]
        sc.fill = styles["total_fill"]
        ac = ws_wash.cell(row=wr, column=6, value=0.0)
        ac.border = styles["cell_border"]
        ac.number_format = num_fmt
        ac.alignment = styles["right"]
        wr += 1
    if wr == 4:
        wr += 1
    ws_wash.cell(row=wr, column=1, value="TOTAL WASH SALES").font = styles["bold_font"]
    for ci in range(1, 6):
        ws_wash.cell(row=wr, column=ci).border = styles["total_border"]
        ws_wash.cell(row=wr, column=ci).fill = styles["total_fill"]
    wt = ws_wash.cell(row=wr, column=6, value=f"=SUM(F4:F{wr-1})")
    wt.font = styles["bold_font"]
    wt.fill = styles["total_fill"]
    wt.border = styles["total_border"]
    wt.number_format = num_fmt
    wt.alignment = styles["right"]
    _set_col_widths(ws_wash, [12, 14, 18, 24, 14, 12])

    # Sheet 5: Materials
    ws_mat = wb.create_sheet("Materials")
    mat_headers = ["Date", "Bill No", "Customer", "Item", "Qty", "Rate", "Line Total"]
    _setup_sheet(ws_mat, f"{workshop_name.upper()} - COUNTER MATERIAL SALES", range_label, f"{len(material_invoices)} bills", len(mat_headers), styles)
    for idx, h in enumerate(mat_headers, start=1):
        c = ws_mat.cell(row=3, column=idx, value=h)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]
    mr = 4
    for inv in material_invoices:
        for item in inv.items.all():
            ws_mat.cell(row=mr, column=1, value=inv.sale_date.strftime("%Y-%m-%d")).border = styles["cell_border"]
            ws_mat.cell(row=mr, column=2, value=inv.external_bill_no or inv.invoice_number).border = styles["cell_border"]
            ws_mat.cell(row=mr, column=3, value=_invoice_customer_label(inv)).border = styles["cell_border"]
            ws_mat.cell(row=mr, column=4, value=item.description).border = styles["cell_border"]
            qc = ws_mat.cell(row=mr, column=5, value=_to_float(item.quantity))
            qc.border = styles["cell_border"]
            qc.number_format = "0.00"
            qc.alignment = styles["right"]
            rc = ws_mat.cell(row=mr, column=6, value=_to_float(item.unit_price))
            rc.border = styles["cell_border"]
            rc.number_format = num_fmt
            rc.alignment = styles["right"]
            ac = ws_mat.cell(row=mr, column=7, value=f"=E{mr}*F{mr}")
            ac.border = styles["cell_border"]
            ac.number_format = num_fmt
            ac.alignment = styles["right"]
            mr += 1
    if mr == 4:
        mr += 1
    ws_mat.cell(row=mr, column=1, value="TOTAL MATERIALS (LINE SUM)").font = styles["bold_font"]
    for ci in range(1, 7):
        ws_mat.cell(row=mr, column=ci).border = styles["total_border"]
        ws_mat.cell(row=mr, column=ci).fill = styles["total_fill"]
    mt = ws_mat.cell(row=mr, column=7, value=f"=SUM(G4:G{mr-1})")
    mt.font = styles["bold_font"]
    mt.fill = styles["total_fill"]
    mt.border = styles["total_border"]
    mt.number_format = num_fmt
    mt.alignment = styles["right"]
    _set_col_widths(ws_mat, [12, 14, 22, 28, 10, 12, 13])

    # Sheet 6: Job Card Invoices
    ws_jc = wb.create_sheet("Job Card Invoices")
    _populate_jobcards_sheet(ws_jc, jobcard_invoices, workshop_name, range_label, tax_label, num_fmt, styles, include_date=True)

    # Sheet 7: Expenses
    ws_exp = wb.create_sheet("Expenses")
    exp_headers = ["Date", "Category", "Description", "Payment Method", "Receipt Ref", "Recorded By", "Amount"]
    _setup_sheet(ws_exp, f"{workshop_name.upper()} - EXPENSES", range_label, f"{len(all_expenses)} entries", len(exp_headers), styles)
    for idx, h in enumerate(exp_headers, start=1):
        c = ws_exp.cell(row=3, column=idx, value=h)
        c.font = styles["sub_font"]
        c.fill = styles["total_fill"]
        c.border = styles["cell_border"]
        c.alignment = styles["center"]
    er = 4
    for exp in all_expenses:
        ws_exp.cell(row=er, column=1, value=exp.expense_date.strftime("%Y-%m-%d")).border = styles["cell_border"]
        ws_exp.cell(row=er, column=2, value=exp.get_category_display()).border = styles["cell_border"]
        ws_exp.cell(row=er, column=3, value=exp.description).border = styles["cell_border"]
        ws_exp.cell(row=er, column=4, value=exp.get_payment_method_display()).border = styles["cell_border"]
        ws_exp.cell(row=er, column=5, value=exp.receipt_ref or "").border = styles["cell_border"]
        ws_exp.cell(row=er, column=6, value=(exp.recorded_by.get_full_name() or exp.recorded_by.username) if exp.recorded_by_id else "").border = styles["cell_border"]
        ac = ws_exp.cell(row=er, column=7, value=_to_float(exp.amount))
        ac.border = styles["cell_border"]
        ac.number_format = num_fmt
        ac.alignment = styles["right"]
        er += 1
    if er == 4:
        er += 1
    ws_exp.cell(row=er, column=1, value="TOTAL EXPENSES").font = styles["bold_font"]
    for ci in range(1, 7):
        ws_exp.cell(row=er, column=ci).border = styles["total_border"]
        ws_exp.cell(row=er, column=ci).fill = styles["total_fill"]
    et = ws_exp.cell(row=er, column=7, value=f"=SUM(G4:G{er-1})")
    et.font = styles["bold_font"]
    et.fill = styles["total_fill"]
    et.border = styles["total_border"]
    et.number_format = num_fmt
    et.alignment = styles["right"]
    _set_col_widths(ws_exp, [12, 16, 28, 15, 16, 16, 12])

    # Sheet 8: Payments
    ws_pay = wb.create_sheet("Payments")
    pay_refs = _populate_payments_sheet(ws_pay, all_payments, workshop_name, range_label, num_fmt, styles, include_date=True)

    # Sheet 9: Pending Credit
    ws_pend = wb.create_sheet("Pending Credit")
    pend_refs = _populate_pending_credit_sheet(ws_pend, pending_invoices, workshop_name, range_label, num_fmt, styles)

    # Now populate Sheet 1: Summary with live cross-sheet links
    _setup_sheet(ws_sum, f"{workshop_name.upper()} - {label.upper()}", range_label, "Executive Summary", 4, styles)
    ws_sum.cell(row=3, column=1, value="Metric").font = styles["sub_font"]
    ws_sum.merge_cells("A3:C3")
    ws_sum.cell(row=3, column=4, value="Amount / Count").font = styles["sub_font"]
    for ci in range(1, 5):
        ws_sum.cell(row=3, column=ci).fill = styles["total_fill"]
        ws_sum.cell(row=3, column=ci).border = styles["cell_border"]

    sum_rows = [
        ("Wash Sales", f"='Daily Breakdown'!B{d_tot}", num_fmt, False),
        ("Lube Sales", f"='Daily Breakdown'!C{d_tot}", num_fmt, False),
        ("Counter Material Sales", f"='Daily Breakdown'!D{d_tot}", num_fmt, False),
        ("Job Card Invoice Sales", f"='Daily Breakdown'!E{d_tot}", num_fmt, False),
        ("TOTAL SALES", f"='Daily Breakdown'!F{d_tot}", num_fmt, True),
        ("Total Discounts", f"='Daily Breakdown'!G{d_tot}", num_fmt, False),
        (f"Total {tax_label}", f"='Daily Breakdown'!H{d_tot}", num_fmt, False),
        ("Cash Collected", f"=Payments!{pay_refs['cash_cell']}", num_fmt, False),
        ("Card Collected", f"=Payments!{pay_refs['card_cell']}", num_fmt, False),
        ("Bank Transfer Collected", f"=Payments!{pay_refs['bank_cell']}", num_fmt, False),
        ("UPI / Other Collected", f"=Payments!{pay_refs['other_cell']}", num_fmt, False),
        ("TOTAL COLLECTED", f"=Payments!{pay_refs['total_cell']}", num_fmt, True),
        ("Cash Expenses", f"='Daily Breakdown'!M{d_tot}", num_fmt, False),
        ("Non-Cash Expenses", f"='Daily Breakdown'!N{d_tot}", num_fmt, False),
        ("TOTAL EXPENSES", f"=Expenses!G{er}", num_fmt, True),
        ("Net Cash Flow (Cash Collected - Cash Exp)", "=D11-D16", num_fmt, True),
        ("Pending Credit Balance", f"='Pending Credit'!{pend_refs['balance_cell']}", num_fmt, False),
        ("Internal Garage Washes (Count)", f"='Daily Breakdown'!P{d_tot}", "0", False),
    ]
    for idx, (metric, formula, fmt, is_bold) in enumerate(sum_rows, start=4):
        ws_sum.merge_cells(f"A{idx}:C{idx}")
        mc = ws_sum.cell(row=idx, column=1, value=metric)
        vc = ws_sum.cell(row=idx, column=4, value=formula)
        mc.font = styles["bold_font"] if is_bold else styles["regular_font"]
        vc.font = styles["bold_font"] if is_bold else styles["regular_font"]
        border = styles["total_border"] if is_bold else styles["cell_border"]
        for ci in range(1, 5):
            ws_sum.cell(row=idx, column=ci).border = border
            if is_bold:
                ws_sum.cell(row=idx, column=ci).fill = styles["total_fill"]
        vc.number_format = fmt
        vc.alignment = styles["right"]

    _set_col_widths(ws_sum, [20, 14, 14, 18])

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output
