from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.db.models import Prefetch

from apps.billing.models import Invoice
from apps.core.currency import get_currency_decimals

from .choices import JobCardStatus
from .models import JobCardService


def _num_format():
    decimals = get_currency_decimals()
    return "0." + ("0" * decimals) if decimals > 0 else "0"


def _to_float(val):
    if val is None:
        return 0.0
    return float(Decimal(str(val)))


def build_job_cards_workbook(queryset, title="Job Cards Report", subtitle=""):
    """
    Export job cards to a formatted Excel workbook with service lines,
    assigned mechanics, progress, odometer, and invoice payment status.
    """
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    workshop_name = getattr(settings, "WORKSHOP_NAME", "Car Care Centre")
    num_fmt = _num_format()

    job_cards = list(
        queryset.select_related("customer", "vehicle").prefetch_related(
            Prefetch(
                "services",
                queryset=JobCardService.objects.filter(is_active=True)
                .select_related("service", "technician")
                .order_by("created_at"),
            )
        )
    )

    job_ids = [jc.pk for jc in job_cards]
    invoices_by_job = {}
    if job_ids:
        for inv in (
            Invoice.objects.filter(job_card_id__in=job_ids, is_active=True)
            .order_by("-created_at")
        ):
            invoices_by_job.setdefault(inv.job_card_id, inv)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Job Cards"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    thin_side = Side(style="thin", color="CBD5E1")
    med_side = Side(style="medium", color="1E293B")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    total_border = Border(left=thin_side, right=thin_side, top=med_side, bottom=med_side)
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    sub_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    total_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    title_font = Font(bold=True, size=13, color="FFFFFF")
    sub_font = Font(bold=True, size=10, color="0F172A")
    bold_font = Font(bold=True, size=10)
    regular_font = Font(size=10)

    headers = [
        "Job No.", "Created Date", "Priority", "Overall Status",
        "Vehicle Reg", "Make / Model", "Odometer (km)",
        "Customer", "Phone", "Services & Statuses", "Mechanic(s)",
        "Progress", "Invoice No.", "Invoice Total", "Payment Status",
    ]
    last_col = get_column_letter(len(headers))
    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"] = f"{workshop_name.upper()} - {title.upper()}"
    ws["A1"].font = title_font
    ws["A1"].fill = header_fill
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    ws.merge_cells(f"A2:{last_col}2")
    ws["A2"] = subtitle or f"{len(job_cards)} job card(s)"
    ws["A2"].font = sub_font
    ws["A2"].fill = sub_fill
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center")

    for idx, label in enumerate(headers, start=1):
        c = ws.cell(row=3, column=idx, value=label)
        c.font = sub_font
        c.fill = total_fill
        c.border = cell_border
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    start_row = 4
    r = start_row
    for jc in job_cards:
        lines = list(jc.services.all())
        services_summary = "; ".join(
            f"{line.service.name} ({line.get_status_display()})" for line in lines
        )
        mechanics = sorted(
            {
                (line.technician.get_full_name() or line.technician.username)
                for line in lines
                if line.technician_id
            }
        )
        done_count = sum(1 for line in lines if line.status == "COMPLETED")
        total_count = len(lines)
        inv = invoices_by_job.get(jc.pk)
        status_label = (
            JobCardStatus(jc.job_status).label
            if hasattr(jc, "job_status") and jc.job_status in JobCardStatus.values
            else ""
        )

        values = [
            jc.job_number,
            jc.created_at.strftime("%Y-%m-%d %H:%M"),
            jc.get_priority_display(),
            status_label,
            jc.vehicle.registration_number,
            f"{jc.vehicle.make} {jc.vehicle.model}".strip(),
            jc.odometer_reading if jc.odometer_reading is not None else "",
            jc.customer.full_name,
            jc.customer.phone_number,
            services_summary,
            ", ".join(mechanics),
            f"{done_count} / {total_count}",
            (inv.external_bill_no or inv.invoice_number) if inv else "",
            _to_float(inv.total_amount) if inv else 0.0,
            inv.get_payment_status_display() if inv else "Not Invoiced",
        ]
        for ci, val in enumerate(values, start=1):
            cell = ws.cell(row=r, column=ci, value=val)
            cell.font = regular_font
            cell.border = cell_border
            if ci == 14:
                cell.number_format = num_fmt
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif ci in (7, 12):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif ci == 10:
                cell.alignment = Alignment(wrap_text=True, vertical="center")
        r += 1

    if r == start_row:
        r += 1
    end_row = r - 1

    ws.cell(row=r, column=1, value="TOTAL").font = bold_font
    ws.cell(row=r, column=1).border = total_border
    ws.cell(row=r, column=1).fill = total_fill
    for ci in range(2, len(headers) + 1):
        cell = ws.cell(row=r, column=ci)
        cell.border = total_border
        cell.fill = total_fill
        cell.font = bold_font
        if ci == 14:
            cell.value = f"=SUM(N{start_row}:N{end_row})"
            cell.number_format = num_fmt
            cell.alignment = Alignment(horizontal="right", vertical="center")
        elif ci == 2:
            cell.value = f"{len(job_cards)} job card(s)"

    widths = [15, 16, 10, 14, 14, 18, 13, 20, 14, 34, 20, 10, 14, 13, 14]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w

    # Sheet 2: Service Lines detail
    ws_lines = wb.create_sheet("Service Lines")
    line_headers = [
        "Job No.", "Created Date", "Vehicle", "Customer",
        "Service", "Unit Price", "Assigned Mechanic", "Line Status",
        "Started At", "Completed At",
    ]
    ws_lines.merge_cells(f"A1:{get_column_letter(len(line_headers))}1")
    ws_lines["A1"] = f"{workshop_name.upper()} - JOB CARD SERVICE LINES"
    ws_lines["A1"].font = title_font
    ws_lines["A1"].fill = header_fill
    ws_lines["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws_lines.row_dimensions[1].height = 24

    for idx, label in enumerate(line_headers, start=1):
        c = ws_lines.cell(row=2, column=idx, value=label)
        c.font = sub_font
        c.fill = total_fill
        c.border = cell_border
        c.alignment = Alignment(horizontal="center", vertical="center")

    lr = 3
    for jc in job_cards:
        for line in jc.services.all():
            vals = [
                jc.job_number,
                jc.created_at.strftime("%Y-%m-%d"),
                jc.vehicle.registration_number,
                jc.customer.full_name,
                line.service.name,
                _to_float(line.unit_price),
                (line.technician.get_full_name() or line.technician.username) if line.technician_id else "Unassigned",
                line.get_status_display(),
                line.started_at.strftime("%Y-%m-%d %H:%M") if line.started_at else "",
                line.completed_at.strftime("%Y-%m-%d %H:%M") if line.completed_at else "",
            ]
            for ci, val in enumerate(vals, start=1):
                cell = ws_lines.cell(row=lr, column=ci, value=val)
                cell.font = regular_font
                cell.border = cell_border
                if ci == 6:
                    cell.number_format = num_fmt
                    cell.alignment = Alignment(horizontal="right", vertical="center")
            lr += 1
    if lr == 3:
        lr += 1
    ws_lines.cell(row=lr, column=1, value="TOTAL").font = bold_font
    ws_lines.cell(row=lr, column=1).border = total_border
    ws_lines.cell(row=lr, column=1).fill = total_fill
    for ci in range(2, len(line_headers) + 1):
        cell = ws_lines.cell(row=lr, column=ci)
        cell.border = total_border
        cell.fill = total_fill
        cell.font = bold_font
        if ci == 6:
            cell.value = f"=SUM(F3:F{lr-1})"
            cell.number_format = num_fmt
            cell.alignment = Alignment(horizontal="right", vertical="center")

    line_widths = [15, 12, 14, 20, 24, 12, 20, 16, 16, 16]
    for idx, w in enumerate(line_widths, start=1):
        ws_lines.column_dimensions[get_column_letter(idx)].width = w

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output
