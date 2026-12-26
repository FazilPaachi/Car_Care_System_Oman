from django.contrib import admin

from .models import DailyClosing, Expense, QuickSalePreset


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("expense_date", "category", "description", "payment_method", "amount", "is_active")
    list_filter = ("category", "payment_method", "expense_date", "is_active")
    search_fields = ("description", "receipt_ref")


@admin.register(DailyClosing)
class DailyClosingAdmin(admin.ModelAdmin):
    list_display = (
        "closing_date",
        "status",
        "total_sales",
        "card_collected_total",
        "cash_expenses_total",
        "expected_cash",
        "counted_cash",
        "cash_variance",
    )
    list_filter = ("status", "closing_date")


@admin.register(QuickSalePreset)
class QuickSalePresetAdmin(admin.ModelAdmin):
    list_display = ("sale_type", "name", "default_price", "sort_order", "is_active")
    list_filter = ("sale_type", "is_active")
    list_editable = ("default_price", "sort_order", "is_active")
