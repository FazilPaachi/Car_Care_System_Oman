from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import ListView

from apps.accounts.mixins import ManageUsersMixin, StaffRequiredMixin, can_manage_users
from apps.billing.models import Invoice, ItemCategory, ItemType, PaymentMethod, SaleType
from apps.billing.services import create_quick_sale
from apps.core.constants import DEFAULT_PAGE_SIZE

from .exports import build_daily_closing_workbook, build_period_report_workbook
from .forms import (
    DailyClosingForm,
    ExpenseForm,
    LubeQuickSaleForm,
    MaterialQuickSaleForm,
    QuickSalePresetForm,
    WashQuickSaleForm,
)
from .models import DailyClosing, Expense, QuickSalePreset, QuickSalePresetType
from .selectors import compute_daily_summary, get_period_report
from .services import (
    assert_day_is_open,
    close_day,
    create_expense,
    delete_expense,
    ensure_default_presets,
    reopen_day,
)


def _parse_date(raw_value, fallback=None):
    if raw_value:
        try:
            return date.fromisoformat(raw_value)
        except ValueError:
            pass
    return fallback or timezone.localdate()


class QuickSaleView(StaffRequiredMixin, View):
    template_name = "dailyclosing/quick_sale.html"

    def _build_context(self, request, active_tab="wash", sale_date=None, wash_form=None, lube_form=None, mat_form=None):
        ensure_default_presets()
        target_date = sale_date or _parse_date(request.GET.get("date"))
        can_override = can_manage_users(request.user)
        wash_presets = QuickSalePreset.objects.filter(
            is_active=True, sale_type=QuickSalePresetType.WASH
        )
        material_presets = QuickSalePreset.objects.filter(
            is_active=True, sale_type=QuickSalePresetType.MATERIAL
        )
        recent_sales = (
            Invoice.objects.filter(
                is_active=True,
                sale_date=target_date,
                sale_type__in=(SaleType.WASH, SaleType.LUBE, SaleType.MATERIAL),
            )
            .prefetch_related("items")
            .order_by("-created_at")[:25]
        )
        summary = compute_daily_summary(target_date)
        return {
            "active_tab": active_tab,
            "target_date": target_date,
            "wash_form": wash_form or WashQuickSaleForm(initial={"sale_date": target_date}),
            "lube_form": lube_form or LubeQuickSaleForm(show_override=can_override, initial={"sale_date": target_date}),
            "mat_form": mat_form or MaterialQuickSaleForm(initial={"sale_date": target_date}),
            "wash_presets": wash_presets,
            "material_presets": material_presets,
            "recent_sales": recent_sales,
            "summary": summary,
            "can_override_tax": can_override,
            "payment_methods": PaymentMethod.choices,
        }

    def get(self, request):
        tab = request.GET.get("tab", "wash")
        if tab not in ("wash", "lube", "material"):
            tab = "wash"
        return render(request, self.template_name, self._build_context(request, active_tab=tab))

    def post(self, request):
        tab = request.POST.get("tab", "wash")
        can_override = can_manage_users(request.user)

        if tab == "wash":
            form = WashQuickSaleForm(request.POST)
            if form.is_valid():
                cd = form.cleaned_data
                try:
                    assert_day_is_open(cd["sale_date"])
                    is_garage = cd["is_internal_garage"]
                    payment_action = cd["payment_action"]
                    payment_method = None if (is_garage or payment_action == "PENDING") else payment_action
                    items = []
                    if not is_garage:
                        items.append(
                            {
                                "item_type": ItemType.SERVICE,
                                "item_category": ItemCategory.WASH,
                                "description": cd["description"],
                                "quantity": Decimal("1.000"),
                                "unit_price": cd["amount"],
                            }
                        )
                    inv = create_quick_sale(
                        sale_type=SaleType.WASH,
                        items=items,
                        sale_date=cd["sale_date"],
                        external_bill_no=cd["external_bill_no"],
                        is_internal_garage=is_garage,
                        tax_rate=Decimal("0.00"),
                        payment_method=payment_method,
                        notes=cd["notes"],
                        created_by=request.user,
                    )
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                else:
                    label = "Internal garage wash" if is_garage else f"Wash sale ({inv.get_payment_status_display()})"
                    messages.success(request, f"{label} saved: {inv.external_bill_no or inv.invoice_number}.")
                    return redirect(f"{request.path}?tab=wash&date={cd['sale_date'].isoformat()}")
            return render(request, self.template_name, self._build_context(request, active_tab="wash", wash_form=form))

        if tab == "lube":
            form = LubeQuickSaleForm(request.POST, show_override=can_override)
            if form.is_valid():
                cd = form.cleaned_data
                try:
                    assert_day_is_open(cd["sale_date"])
                    items = []
                    if (cd.get("oil_amount") or Decimal("0")) > 0:
                        items.append({
                            "item_type": ItemType.PART,
                            "item_category": ItemCategory.OIL,
                            "description": cd.get("oil_description") or "Engine Oil",
                            "quantity": Decimal("1.000"),
                            "unit_price": cd["oil_amount"],
                        })
                    if (cd.get("filter_amount") or Decimal("0")) > 0:
                        items.append({
                            "item_type": ItemType.PART,
                            "item_category": ItemCategory.FILTER,
                            "description": cd.get("filter_description") or "Oil Filter",
                            "quantity": Decimal("1.000"),
                            "unit_price": cd["filter_amount"],
                        })
                    if (cd.get("plug_amount") or Decimal("0")) > 0:
                        items.append({
                            "item_type": ItemType.PART,
                            "item_category": ItemCategory.PLUG,
                            "description": cd.get("plug_description") or "Plug / Washer",
                            "quantity": Decimal("1.000"),
                            "unit_price": cd["plug_amount"],
                        })
                    if (cd.get("labour_amount") or Decimal("0")) > 0:
                        items.append({
                            "item_type": ItemType.SERVICE,
                            "item_category": ItemCategory.LABOUR,
                            "description": "Lube Service Labour",
                            "quantity": Decimal("1.000"),
                            "unit_price": cd["labour_amount"],
                        })
                    if (cd.get("wash_addon_amount") or Decimal("0")) > 0:
                        items.append({
                            "item_type": ItemType.SERVICE,
                            "item_category": ItemCategory.WASH,
                            "description": "Car Wash (add-on)",
                            "quantity": Decimal("1.000"),
                            "unit_price": cd["wash_addon_amount"],
                        })

                    payment_action = cd["payment_action"]
                    payment_method = None if payment_action == "PENDING" else payment_action
                    inv = create_quick_sale(
                        sale_type=SaleType.LUBE,
                        items=items,
                        sale_date=cd["sale_date"],
                        external_bill_no=cd["external_bill_no"],
                        vehicle_plate=cd["vehicle_plate"],
                        vehicle_plate_code=cd["vehicle_plate_code"],
                        vehicle_make=cd["vehicle_make"],
                        contact_phone=cd["contact_phone"],
                        tax_rate=cd["tax_rate"],
                        tax_amount_override=cd.get("tax_override_amount") if can_override else None,
                        tax_override_note=cd.get("tax_override_note", "") if can_override else "",
                        payment_method=payment_method,
                        created_by=request.user,
                    )
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                else:
                    messages.success(request, f"Lube sale saved: {inv.external_bill_no or inv.invoice_number}.")
                    return redirect(f"{request.path}?tab=lube&date={cd['sale_date'].isoformat()}")
            return render(request, self.template_name, self._build_context(request, active_tab="lube", lube_form=form))

        # Material sale
        form = MaterialQuickSaleForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                assert_day_is_open(cd["sale_date"])
                payment_action = cd["payment_action"]
                payment_method = None if payment_action == "PENDING" else payment_action
                inv = create_quick_sale(
                    sale_type=SaleType.MATERIAL,
                    items=[
                        {
                            "item_type": ItemType.PART,
                            "item_category": ItemCategory.MATERIAL,
                            "description": cd["description"],
                            "quantity": cd["quantity"],
                            "unit_price": cd["unit_price"],
                        }
                    ],
                    sale_date=cd["sale_date"],
                    external_bill_no=cd["external_bill_no"],
                    tax_rate=Decimal("0.00"),
                    payment_method=payment_method,
                    created_by=request.user,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, f"Material sale saved: {inv.external_bill_no or inv.invoice_number}.")
                return redirect(f"{request.path}?tab=material&date={cd['sale_date'].isoformat()}")
        return render(request, self.template_name, self._build_context(request, active_tab="material", mat_form=form))


class ExpenseListCreateView(StaffRequiredMixin, View):
    template_name = "dailyclosing/expenses.html"

    def _context(self, request, form=None):
        target_date = _parse_date(request.GET.get("date"))
        expenses = Expense.objects.filter(
            is_active=True, expense_date=target_date
        ).select_related("recorded_by")
        summary = compute_daily_summary(target_date)
        return {
            "target_date": target_date,
            "expenses": expenses,
            "summary": summary,
            "form": form or ExpenseForm(initial={"expense_date": target_date}),
            "is_day_closed": bool(summary["closing"] and summary["closing"].is_closed),
        }

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        form = ExpenseForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                create_expense(
                    expense_date=cd["expense_date"],
                    category=cd["category"],
                    description=cd["description"],
                    amount=cd["amount"],
                    payment_method=cd["payment_method"],
                    receipt_ref=cd["receipt_ref"],
                    notes=cd["notes"],
                    recorded_by=request.user,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, f"Expense '{cd['description']}' recorded.")
                return redirect(f"{request.path}?date={cd['expense_date'].isoformat()}")
        return render(request, self.template_name, self._context(request, form=form))


class ExpenseDeleteView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        expense = get_object_or_404(Expense, pk=pk, is_active=True)
        d = expense.expense_date.isoformat()
        try:
            delete_expense(expense)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Removed expense '{expense.description}'.")
        return redirect(f"/closing/expenses/?date={d}")


class DailyClosingView(StaffRequiredMixin, View):
    template_name = "dailyclosing/daily_closing.html"

    def _context(self, request, target_date, form=None):
        summary = compute_daily_summary(target_date)
        closing = summary["closing"]
        if form is None:
            initial = {
                "opening_cash": summary["opening_cash"],
                "counted_cash": closing.counted_cash if (closing and closing.counted_cash is not None) else summary["expected_cash"],
                "bank_name": closing.bank_name if closing else "NBO",
                "bank_balance": closing.bank_balance if closing else None,
                "custodian_name": closing.custodian_name if closing else "",
                "custodian_cash_balance": closing.custodian_cash_balance if closing else None,
                "notes": closing.notes if closing else "",
            }
            form = DailyClosingForm(initial=initial)

        return {
            "target_date": target_date,
            "summary": summary,
            "closing": closing,
            "form": form,
            "can_reopen": can_manage_users(request.user),
        }

    def get(self, request):
        target_date = _parse_date(request.GET.get("date"))
        return render(request, self.template_name, self._context(request, target_date))

    def post(self, request):
        target_date = _parse_date(request.POST.get("closing_date") or request.GET.get("date"))
        form = DailyClosingForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                closing = close_day(
                    target_date,
                    opening_cash=cd["opening_cash"],
                    counted_cash=cd["counted_cash"],
                    notes=cd["notes"],
                    bank_name=cd["bank_name"],
                    bank_balance=cd["bank_balance"],
                    custodian_name=cd["custodian_name"],
                    custodian_cash_balance=cd["custodian_cash_balance"],
                    closed_by=request.user,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"Closed {target_date}: {closing.variance_label}.",
                )
                return redirect(f"{request.path}?date={target_date.isoformat()}")
        return render(request, self.template_name, self._context(request, target_date, form=form))


class DailyClosingReopenView(ManageUsersMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        closing = get_object_or_404(DailyClosing, pk=pk, is_active=True)
        try:
            reopen_day(closing, actor=request.user, reason=request.POST.get("reason", ""))
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"{closing.closing_date} reopened for editing.")
        return redirect(f"/closing/?date={closing.closing_date.isoformat()}")


class DailyClosingHistoryView(StaffRequiredMixin, ListView):
    model = DailyClosing
    template_name = "dailyclosing/closing_history.html"
    context_object_name = "closings"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        return DailyClosing.objects.filter(is_active=True).select_related("closed_by")


class DailyClosingExportView(StaffRequiredMixin, View):
    def get(self, request, target_date):
        d = _parse_date(target_date)
        buf = build_daily_closing_workbook(d)
        filename = f"daily_sales_closing_{d.isoformat()}.xlsx"
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class DailyClosingPrintView(StaffRequiredMixin, View):
    def get(self, request, target_date):
        d = _parse_date(target_date)
        summary = compute_daily_summary(d)
        return render(
            request,
            "dailyclosing/closing_print.html",
            {"target_date": d, "summary": summary, "closing": summary["closing"]},
        )


def _resolve_report_dates(request):
    today = timezone.localdate()
    preset = request.GET.get("range", "")
    start_raw = request.GET.get("start")
    end_raw = request.GET.get("end")
    if start_raw or end_raw:
        start_date = _parse_date(start_raw, fallback=today - timedelta(days=6))
        end_date = _parse_date(end_raw, fallback=today)
        label = "Sales Report"
    elif preset == "today":
        start_date = end_date = today
        label = "Daily Sales Report"
    elif preset == "week":
        start_date = today - timedelta(days=today.weekday())
        end_date = today
        label = "Weekly Sales Report"
    elif preset == "month":
        start_date = today.replace(day=1)
        end_date = today
        label = "Monthly Sales Report"
    elif preset == "7d":
        start_date = today - timedelta(days=6)
        end_date = today
        label = "7-Day Sales Report"
    else:
        start_date = today - timedelta(days=6)
        end_date = today
        label = "Sales Report"
    if start_date > end_date:
        start_date, end_date = end_date, start_date
    return start_date, end_date, preset, label


class PeriodReportView(StaffRequiredMixin, View):
    template_name = "dailyclosing/period_report.html"

    def get(self, request):
        start_date, end_date, preset, _label = _resolve_report_dates(request)
        report = get_period_report(start_date, end_date)
        return render(
            request,
            self.template_name,
            {"report": report, "active_range": preset},
        )


class PeriodReportExportView(StaffRequiredMixin, View):
    def get(self, request):
        start_date, end_date, preset, label = _resolve_report_dates(request)
        buf = build_period_report_workbook(start_date, end_date, label=label)
        tag = preset if preset in ("today", "week", "7d", "month") else "custom"
        filename = f"sales_report_{tag}_{start_date.isoformat()}_to_{end_date.isoformat()}.xlsx"
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class QuickSalePresetListView(ManageUsersMixin, View):
    template_name = "dailyclosing/presets.html"

    def get(self, request):
        ensure_default_presets()
        return render(
            request,
            self.template_name,
            {
                "presets": QuickSalePreset.objects.all(),
                "form": QuickSalePresetForm(),
            },
        )

    def post(self, request):
        form = QuickSalePresetForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            QuickSalePreset.objects.update_or_create(
                sale_type=cd["sale_type"],
                name=cd["name"].strip(),
                defaults={
                    "default_price": cd["default_price"],
                    "sort_order": cd["sort_order"],
                    "is_active": True,
                },
            )
            messages.success(request, f"Saved preset '{cd['name']}'.")
            return redirect("dailyclosing:presets")
        return render(
            request,
            self.template_name,
            {"presets": QuickSalePreset.objects.all(), "form": form},
        )


class QuickSalePresetToggleView(ManageUsersMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        preset = get_object_or_404(QuickSalePreset, pk=pk)
        preset.is_active = not preset.is_active
        preset.save(update_fields=["is_active", "updated_at"])
        state = "activated" if preset.is_active else "deactivated"
        messages.success(request, f"Preset '{preset.name}' {state}.")
        return redirect("dailyclosing:presets")


class QuickSalePresetEditView(ManageUsersMixin, View):
    template_name = "dailyclosing/presets.html"

    def get(self, request, pk):
        preset = get_object_or_404(QuickSalePreset, pk=pk)
        form = QuickSalePresetForm(
            initial={
                "sale_type": preset.sale_type,
                "name": preset.name,
                "default_price": preset.default_price,
                "sort_order": preset.sort_order,
            }
        )
        return render(
            request,
            self.template_name,
            {
                "presets": QuickSalePreset.objects.all(),
                "form": form,
                "editing_preset": preset,
            },
        )

    def post(self, request, pk):
        preset = get_object_or_404(QuickSalePreset, pk=pk)
        form = QuickSalePresetForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            conflict = QuickSalePreset.objects.filter(
                sale_type=cd["sale_type"],
                name=cd["name"].strip(),
            ).exclude(pk=preset.pk)
            if conflict.exists():
                form.add_error("name", "A preset with this name already exists for this type.")
            else:
                preset.sale_type = cd["sale_type"]
                preset.name = cd["name"].strip()
                preset.default_price = cd["default_price"]
                preset.sort_order = cd["sort_order"]
                preset.save()
                messages.success(request, f"Updated preset '{preset.name}'.")
                return redirect("dailyclosing:presets")
        return render(
            request,
            self.template_name,
            {
                "presets": QuickSalePreset.objects.all(),
                "form": form,
                "editing_preset": preset,
            },
        )


class QuickSalePresetDeleteView(ManageUsersMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        preset = get_object_or_404(QuickSalePreset, pk=pk)
        name = preset.name
        preset.delete()
        messages.success(request, f"Removed preset '{name}'.")
        return redirect("dailyclosing:presets")
