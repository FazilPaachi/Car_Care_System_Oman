from django.contrib import admin

from .models import StockItem, StockMovement


class StockMovementInline(admin.TabularInline):
    model = StockMovement
    extra = 0
    readonly_fields = ("movement_type", "quantity_change", "balance_after", "reference", "note", "recorded_by", "created_at")


@admin.register(StockItem)
class StockItemAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sku",
        "category",
        "quantity",
        "unit",
        "reorder_level",
        "cost_price",
        "selling_price",
        "is_active",
    )
    list_filter = ("category", "is_active")
    search_fields = ("name", "sku", "supplier_name")
    inlines = [StockMovementInline]
