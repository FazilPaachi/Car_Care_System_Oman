from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.core.currency import quantize_money

from .forms import StockAdjustForm, StockItemForm
from .models import StockCategory, StockItem
from .services import adjust_stock, build_stock_workbook, delete_stock_item


class StockListView(StaffRequiredMixin, ListView):
    model = StockItem
    template_name = "inventory/stock_list.html"
    context_object_name = "items"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        qs = StockItem.objects.filter(is_active=True)
        category = self.request.GET.get("category", "")
        low_only = self.request.GET.get("low", "") == "1"
        search = (self.request.GET.get("search") or "").strip()

        if category in StockCategory.values:
            qs = qs.filter(category=category)
        if low_only:
            qs = qs.filter(quantity__lte=F("reorder_level"))
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(sku__icontains=search)
                | Q(supplier_name__icontains=search)
            )
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        all_active = StockItem.objects.filter(is_active=True)
        low_count = all_active.filter(quantity__lte=F("reorder_level")).count()
        total_value = all_active.aggregate(
            val=Sum(F("quantity") * F("cost_price"))
        )["val"] or Decimal("0")

        context["category_choices"] = StockCategory.choices
        context["current_category"] = self.request.GET.get("category", "")
        context["low_only"] = self.request.GET.get("low", "") == "1"
        context["search"] = (self.request.GET.get("search") or "").strip()
        context["total_items"] = all_active.count()
        context["low_stock_count"] = low_count
        context["total_stock_value"] = quantize_money(total_value)
        return context


class StockCreateView(StaffRequiredMixin, CreateView):
    model = StockItem
    form_class = StockItemForm
    template_name = "inventory/stock_form.html"
    success_url = reverse_lazy("inventory:list")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Added stock item '{self.object.name}'.")
        return response


class StockUpdateView(StaffRequiredMixin, UpdateView):
    model = StockItem
    form_class = StockItemForm
    template_name = "inventory/stock_form.html"
    success_url = reverse_lazy("inventory:list")

    def get_queryset(self):
        return StockItem.objects.filter(is_active=True)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Updated stock item '{self.object.name}'.")
        return response


class StockDetailView(StaffRequiredMixin, DetailView):
    model = StockItem
    template_name = "inventory/stock_detail.html"
    context_object_name = "item"

    def get_queryset(self):
        return StockItem.objects.filter(is_active=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["adjust_form"] = StockAdjustForm()
        context["movements"] = self.object.movements.select_related(
            "recorded_by"
        ).order_by("-created_at")[:30]
        return context


class StockAdjustView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        item = get_object_or_404(StockItem, pk=pk, is_active=True)
        form = StockAdjustForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                updated, _ = adjust_stock(
                    item,
                    movement_type=cd["movement_type"],
                    quantity=cd["quantity"],
                    reference=cd["reference"],
                    note=cd["note"],
                    user=request.user,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"Stock updated: {updated.name} now has {updated.quantity} {updated.unit}.",
                )
        else:
            messages.error(request, "Enter a valid movement type and quantity.")
        return redirect("inventory:detail", pk=item.pk)


class StockDeleteView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        item = get_object_or_404(StockItem, pk=pk, is_active=True)
        name = item.name
        delete_stock_item(item)
        messages.success(request, f"Removed stock item '{name}'.")
        return redirect("inventory:list")


class StockExportView(StaffRequiredMixin, View):
    def get(self, request):
        buf = build_stock_workbook()
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="stock_inventory.xlsx"'
        return response
