from decimal import Decimal
from io import BytesIO

from django.conf import settings

from apps.billing.models import ItemCategory, PaymentMethod, PaymentStatus
from apps.core.currency import get_currency_decimals, get_tax_label

from .selectors import compute_daily_summary


def _num_format():
    decimals = get_currency_decimals()
    return "0." + ("0" * decimals) if decimals > 0 else "0"


def _to_float(val):
    if val is None:
        return 0.0
    return float(Decimal(str(val)))


def build_daily_closing_workbook(target_date):
    """
    Generate a clean 2-sheet Excel workbook ('Lube' and 'Wash') matching the
    workshop's familiar daily sales and cash closing layout, with live formulas
    and zero scratchpad clutter.
    """
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    summary = compute_daily_summary(target_date)
    workshop_name = getattr(settings, "WORKSHOP_NAME", "Car Care Centre")
    tax_label = get_tax_label()
    num_fmt = _num_format()

    wb = openpyxl.Workbook()

    thin_side = Side(style="thin", color="CBD5E1")
    med_side = Side(style="medium", color="1E293B")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    total_border = Border(left=thin_side, right=thin_side, top=med_side, bottom=med_side)

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    sub_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    total_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    warn_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    ok_fill = PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid")
    short_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")

    title_font = Font(bold=True, size=13, color="FFFFFF")
    sub_font = Font(bold=True, size=10, color="0F172A")
    bold_font = Font(bold=True, size=10)
    regular_font = Font(size=10)

    # ------------------------------------------------------------------
    # Sheet 1: Lube
    # ------------------------------------------------------------------
    ws_lube = wb.active
    ws_lube.title = "Lube"
    ws_lube.page_setup.orientation = ws_lube.ORIENTATION_LANDSCAPE
    ws_lube.page_setup.fitToWidth = 1
    ws_lube.page_setup.fitToHeight = 0

    month_label = target_date.strftime("%B %Y").upper()
    date_label = target_date.strftime("%d - %m - %Y")

    ws_lube.merge_cells("A1:P1")
    ws_lube["A1"] = f"{workshop_name.upper()} - DAILY SALES REPORT - LUBE SECTION - {month_label}"
    ws_lube["A1"].font = title_font
    ws_lube["A1"].fill = header_fill
    ws_lube["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_lube.row_dimensions[1].height = 24

    ws_lube.merge_cells("A2:M2")
    ws_lube["A2"] = "VEHICLE SERVICE - LUBE SALES REPORT"
    ws_lube["A2"].font = sub_font
    ws_lube["A2"].fill = sub_fill
    ws_lube["A2"].alignment = Alignment(horizontal="left", vertical="center")
    ws_lube.merge_cells("N2:P2")
    ws_lube["N2"] = f"DATE: {date_label}"
    ws_lube["N2"].font = sub_font
    ws_lube["N2"].fill = sub_fill
    ws_lube["N2"].alignment = Alignment(horizontal="right", vertical="center")

    lube_headers = [
        "B.No", "Veh No", "Code", "Veh Make", "Telephone",
        "Eng Oil", "Amount", "Filter", "Amount", "Plug", "Amount",
        "Labour", tax_label, "LUBE TOTAL", "Wash", "Combined Total",
    ]
    for idx, label in enumerate(lube_headers, start=1):
        c = ws_lube.cell(row=3, column=idx, value=label)
        c.font = sub_font
        c.fill = total_fill
        c.border = cell_border
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    row_num = 4
    lube_start_row = 4
    for inv in summary["lube_invoices"]:
        oil_label = filter_label = plug_label = ""
        oil_amt = filter_amt = plug_amt = labour_amt = wash_amt = Decimal("0")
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
            elif cat == ItemCategory.LABOUR:
                labour_amt += item.line_total
            elif cat == ItemCategory.WASH:
                wash_amt += item.line_total
            else:
                # Place uncategorized items under labour/service so row totals still match
                labour_amt += item.line_total

        values = [
            inv.external_bill_no or inv.invoice_number,
            inv.vehicle_plate or (inv.job_card.vehicle.registration_number if inv.job_card else ""),
            inv.vehicle_plate_code,
            inv.vehicle_make or (inv.job_card.vehicle.make if inv.job_card else ""),
            inv.display_phone or "",
            oil_label, _to_float(oil_amt),
            filter_label, _to_float(filter_amt),
            plug_label, _to_float(plug_amt),
            _to_float(labour_amt),
            _to_float(inv.tax_amount),
            f"=G{row_num}+I{row_num}+K{row_num}+L{row_num}+M{row_num}",
            _to_float(wash_amt),
            f"=N{row_num}+O{row_num}",
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws_lube.cell(row=row_num, column=col_idx, value=val)
            cell.font = regular_font
            cell.border = cell_border
            if col_idx in (7, 9, 11, 12, 13, 14, 15, 16):
                cell.number_format = num_fmt
                cell.alignment = Alignment(horizontal="right")
        row_num += 1

    # Ensure at least one blank row if no lube jobs so SUM ranges stay valid
    if row_num == lube_start_row:
        row_num += 1
    lube_end_row = row_num - 1

    # Totals row
    ws_lube.cell(row=row_num, column=1, value="TOTAL").font = bold_font
    ws_lube.cell(row=row_num, column=1).border = total_border
    ws_lube.cell(row=row_num, column=1).fill = total_fill
    for col_idx in range(2, 17):
        cell = ws_lube.cell(row=row_num, column=col_idx)
        cell.border = total_border
        cell.fill = total_fill
        cell.font = bold_font
        if col_idx in (7, 9, 11, 12, 13, 14, 15, 16):
            cl = get_column_letter(col_idx)
            cell.value = f"=SUM({cl}{lube_start_row}:{cl}{lube_end_row})"
            cell.number_format = num_fmt
            cell.alignment = Alignment(horizontal="right")
    lube_total_row = row_num

    # Materials sales table
    mat_header_row = lube_total_row + 2
    ws_lube.merge_cells(f"A{mat_header_row}:E{mat_header_row}")
    mh = ws_lube.cell(row=mat_header_row, column=1, value="MATERIALS / COUNTER SALES")
    mh.font = sub_font
    mh.fill = sub_fill
    mh.border = cell_border

    for idx, label in enumerate(["Bill No", "Item", "Qty", "Rate", "Amount"], start=1):
        c = ws_lube.cell(row=mat_header_row + 1, column=idx, value=label)
        c.font = bold_font
        c.fill = total_fill
        c.border = cell_border

    mat_start = mat_header_row + 2
    mat_row = mat_start
    for inv, item in summary["material_lines"]:
        ws_lube.cell(row=mat_row, column=1, value=inv.external_bill_no or inv.invoice_number).border = cell_border
        ws_lube.cell(row=mat_row, column=2, value=item.description).border = cell_border
        qc = ws_lube.cell(row=mat_row, column=3, value=_to_float(item.quantity))
        qc.border = cell_border
        qc.number_format = "0.00"
        rc = ws_lube.cell(row=mat_row, column=4, value=_to_float(item.unit_price))
        rc.border = cell_border
        rc.number_format = num_fmt
        ac = ws_lube.cell(row=mat_row, column=5, value=f"=C{mat_row}*D{mat_row}")
        ac.border = cell_border
        ac.number_format = num_fmt
        mat_row += 1
    if mat_row == mat_start:
        mat_row += 1
    mat_end = mat_row - 1
    ws_lube.cell(row=mat_row, column=1, value="MATERIALS TOTAL").font = bold_font
    ws_lube.cell(row=mat_row, column=1).border = total_border
    ws_lube.cell(row=mat_row, column=1).fill = total_fill
    for c_i in range(2, 5):
        cc = ws_lube.cell(row=mat_row, column=c_i)
        cc.border = total_border
        cc.fill = total_fill
    mat_total_cell = ws_lube.cell(row=mat_row, column=5, value=f"=SUM(E{mat_start}:E{mat_end})")
    mat_total_cell.font = bold_font
    mat_total_cell.fill = total_fill
    mat_total_cell.border = total_border
    mat_total_cell.number_format = num_fmt

    # Summary block on Lube sheet (linked by formulas)
    sum_row = mat_header_row
    ws_lube.cell(row=sum_row, column=12, value="SUMMARY").font = sub_font
    ws_lube.cell(row=sum_row, column=12).fill = sub_fill
    ws_lube.cell(row=sum_row, column=12).border = cell_border
    ws_lube.cell(row=sum_row, column=13).fill = sub_fill
    ws_lube.cell(row=sum_row, column=13).border = cell_border
    ws_lube.cell(row=sum_row, column=14).fill = sub_fill
    ws_lube.cell(row=sum_row, column=14).border = cell_border

    summary_lines = [
        ("Lube Jobs Total", f"=N{lube_total_row}"),
        ("Materials Sales Total", f"=E{mat_row}"),
        ("LUBE SECTION TOTAL", f"=N{sum_row+1}+N{sum_row+2}"),
    ]
    for offset, (label, formula) in enumerate(summary_lines, start=1):
        ws_lube.merge_cells(f"L{sum_row+offset}:M{sum_row+offset}")
        lc = ws_lube.cell(row=sum_row + offset, column=12, value=label)
        lc.font = bold_font if offset == 3 else regular_font
        lc.border = total_border if offset == 3 else cell_border
        if offset == 3:
            lc.fill = total_fill
        vc = ws_lube.cell(row=sum_row + offset, column=14, value=formula)
        vc.font = bold_font if offset == 3 else regular_font
        vc.border = total_border if offset == 3 else cell_border
        vc.number_format = num_fmt
        if offset == 3:
            vc.fill = total_fill
    lube_grand_ref = f"Lube!N{sum_row+3}"

    lube_widths = [12, 11, 7, 13, 13, 16, 10, 14, 10, 11, 10, 10, 10, 12, 10, 14]
    for idx, w in enumerate(lube_widths, start=1):
        ws_lube.column_dimensions[get_column_letter(idx)].width = w

    # ------------------------------------------------------------------
    # Sheet 2: Wash & Daily Closing
    # ------------------------------------------------------------------
    ws_wash = wb.create_sheet("Wash")
    ws_wash.page_setup.orientation = ws_wash.ORIENTATION_LANDSCAPE
    ws_wash.page_setup.fitToWidth = 1
    ws_wash.page_setup.fitToHeight = 0

    ws_wash.merge_cells("A1:J1")
    ws_wash["A1"] = f"{workshop_name.upper()} - DAILY SALES & CASH CLOSING - {month_label}"
    ws_wash["A1"].font = title_font
    ws_wash["A1"].fill = header_fill
    ws_wash["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_wash.row_dimensions[1].height = 24

    ws_wash.merge_cells("A2:H2")
    ws_wash["A2"] = "VEHICLE WASH - BILL LIST"
    ws_wash["A2"].font = sub_font
    ws_wash["A2"].fill = sub_fill
    ws_wash.merge_cells("I2:J2")
    ws_wash["I2"] = date_label
    ws_wash["I2"].font = sub_font
    ws_wash["I2"].fill = sub_fill
    ws_wash["I2"].alignment = Alignment(horizontal="right")

    # Build unified wash bill entries (standalone wash + lube wash add-ons + garage)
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

    # Layout in 5 pairs of (Bill, Amount) columns, 40 rows per column (same familiar grid!)
    ROWS_PER_COL = 40
    for grp in range(5):
        bc = grp * 2 + 1
        ac = bc + 1
        hc1 = ws_wash.cell(row=3, column=bc, value="Bill")
        hc2 = ws_wash.cell(row=3, column=ac, value="Amount")
        for hc in (hc1, hc2):
            hc.font = sub_font
            hc.fill = total_fill
            hc.border = cell_border
            hc.alignment = Alignment(horizontal="center")

    max_row_used = 4
    for idx, (bill_no, amt, _note) in enumerate(wash_entries[:200]):
        grp = idx // ROWS_PER_COL
        offset = idx % ROWS_PER_COL
        r = 4 + offset
        max_row_used = max(max_row_used, r)
        bc = grp * 2 + 1
        ac = bc + 1
        cb = ws_wash.cell(row=r, column=bc, value=bill_no)
        ca = ws_wash.cell(row=r, column=ac, value=amt)
        cb.border = cell_border
        ca.border = cell_border
        if isinstance(amt, (int, float)):
            ca.number_format = num_fmt
            ca.alignment = Alignment(horizontal="right")
        else:
            ca.alignment = Alignment(horizontal="center")
            ca.fill = warn_fill

    # Per-column subtotals
    sum_r = max_row_used + 1
    amt_cols = []
    for grp in range(5):
        bc = grp * 2 + 1
        ac = bc + 1
        cl = get_column_letter(ac)
        amt_cols.append(f"{cl}{sum_r}")
        tc = ws_wash.cell(row=sum_r, column=ac, value=f"=SUM({cl}4:{cl}{max_row_used})")
        tc.font = bold_font
        tc.fill = total_fill
        tc.border = total_border
        tc.number_format = num_fmt
        lc = ws_wash.cell(row=sum_r, column=bc, value="Sub")
        lc.font = bold_font
        lc.fill = total_fill
        lc.border = total_border

    ws_wash.cell(row=sum_r, column=11, value="WASH TOTAL").font = bold_font
    wash_total_cell = ws_wash.cell(row=sum_r, column=12, value=f"=SUM({','.join(amt_cols)})")
    wash_total_cell.font = bold_font
    wash_total_cell.fill = total_fill
    wash_total_cell.border = total_border
    wash_total_cell.number_format = num_fmt
    wash_total_ref = f"L{sum_r}"

    # Daily Closing Reconciliation Block (linked live by Excel formulas)
    cr = sum_r + 2
    ws_wash.merge_cells(f"A{cr}:C{cr}")
    ch = ws_wash.cell(row=cr, column=1, value="DAILY CASH CLOSING SUMMARY")
    ch.font = title_font
    ch.fill = header_fill
    ws_wash.cell(row=cr, column=4).fill = header_fill

    closing_obj = summary["closing"]
    counted_val = _to_float(closing_obj.counted_cash) if closing_obj and closing_obj.counted_cash is not None else 0.0

    # Expenses itemized block beside the closing block
    exp_start_row = cr + 2
    ws_wash.merge_cells(f"F{cr}:I{cr}")
    eh = ws_wash.cell(row=cr, column=6, value="ITEMIZED EXPENSES")
    eh.font = title_font
    eh.fill = header_fill
    for idx, label in enumerate(["Category", "Description", "Method", "Amount"], start=6):
        hc = ws_wash.cell(row=cr + 1, column=idx, value=label)
        hc.font = bold_font
        hc.fill = total_fill
        hc.border = cell_border

    er = exp_start_row
    for exp in summary["expenses"]:
        ws_wash.cell(row=er, column=6, value=exp.get_category_display()).border = cell_border
        ws_wash.cell(row=er, column=7, value=exp.description).border = cell_border
        ws_wash.cell(row=er, column=8, value=exp.get_payment_method_display()).border = cell_border
        ec = ws_wash.cell(row=er, column=9, value=_to_float(exp.amount))
        ec.border = cell_border
        ec.number_format = num_fmt
        er += 1
    if er == exp_start_row:
        er += 1
    exp_end_row = er - 1
    ws_wash.cell(row=er, column=6, value="CASH EXPENSES").font = bold_font
    ws_wash.cell(row=er, column=6).border = total_border
    cash_exp_cell = ws_wash.cell(
        row=er, column=9, value=f'=SUMIF(H{exp_start_row}:H{exp_end_row},"Cash",I{exp_start_row}:I{exp_end_row})'
    )
    cash_exp_cell.font = bold_font
    cash_exp_cell.border = total_border
    cash_exp_cell.number_format = num_fmt
    cash_exp_ref = f"I{er}"

    non_cash_exp_r = er + 1
    ws_wash.cell(row=non_cash_exp_r, column=6, value="NON-CASH EXPENSES").font = regular_font
    non_cash_exp_cell = ws_wash.cell(
        row=non_cash_exp_r,
        column=9,
        value=f"=SUM(I{exp_start_row}:I{exp_end_row})-{cash_exp_ref}",
    )
    non_cash_exp_cell.number_format = num_fmt

    closing_rows = [
        ("Opening Cash Balance", _to_float(summary["opening_cash"]), False, None),
        ("Wash Sales", f"={wash_total_ref}", False, None),
        ("Lube & Materials Sales", f"={lube_grand_ref}", False, None),
        ("Job Card Sales", _to_float(summary["jobcard_sales_total"]), False, None),
        ("TOTAL SALES", f"=SUM(D{cr+2}:D{cr+4})", True, total_fill),
        ("Less: Card / Bank / Other Paid", _to_float(summary["non_cash_collected_total"]), False, None),
        ("Less: Pending (Unpaid) Credit", _to_float(summary["pending_credit_total"]), False, None),
        ("Add: Prior-Day Bills Paid Cash", _to_float(summary["prior_day_collected_total"]), False, None),
        ("Less: Cash Expenses", f"={cash_exp_ref}", False, None),
        ("EXPECTED CASH IN DRAWER", f"=D{cr+1}+{_to_float(summary['cash_collected_total'])}-{cash_exp_ref}", True, total_fill),
        ("COUNTED CASH", counted_val, True, None),
        (
            "VARIANCE (Excess + / Short -)",
            f"=D{cr+11}-D{cr+10}",
            True,
            ok_fill if (closing_obj and closing_obj.cash_variance == 0) else short_fill,
        ),
    ]
    for idx, (label, val, is_bold, fill) in enumerate(closing_rows, start=1):
        rr = cr + idx
        ws_wash.merge_cells(f"A{rr}:C{rr}")
        lc = ws_wash.cell(row=rr, column=1, value=label)
        vc = ws_wash.cell(row=rr, column=4, value=val)
        lc.font = bold_font if is_bold else regular_font
        vc.font = bold_font if is_bold else regular_font
        lc.border = total_border if is_bold else cell_border
        vc.border = total_border if is_bold else cell_border
        vc.number_format = num_fmt
        vc.alignment = Alignment(horizontal="right")
        if fill:
            lc.fill = fill
            vc.fill = fill

    # Optional bank / custodian balance notes
    note_row = cr + len(closing_rows) + 2
    if closing_obj:
        if closing_obj.bank_balance is not None:
            ws_wash.cell(
                row=note_row,
                column=1,
                value=f"Balance in {closing_obj.bank_name or 'Bank'}: {closing_obj.bank_balance}",
            ).font = regular_font
            note_row += 1
        if closing_obj.custodian_cash_balance is not None:
            ws_wash.cell(
                row=note_row,
                column=1,
                value=f"Cash in Hand ({closing_obj.custodian_name or 'Custodian'}): {closing_obj.custodian_cash_balance}",
            ).font = regular_font
            note_row += 1
        if closing_obj.notes:
            ws_wash.cell(row=note_row, column=1, value=f"Notes: {closing_obj.notes}").font = regular_font

    wash_widths = [11, 10, 11, 14, 11, 18, 22, 12, 12, 10, 12, 12]
    for idx, w in enumerate(wash_widths, start=1):
        ws_wash.column_dimensions[get_column_letter(idx)].width = w

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output
