from django.contrib import admin

from .models import Invoice, InvoiceItem


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    readonly_fields = ("line_total",)


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "job_card",
        "customer",
        "total_amount",
        "amount_paid",
        "payment_status",
        "created_at",
    )
    list_filter = ("payment_status", "payment_method", "created_at")
    search_fields = (
        "invoice_number",
        "job_card__job_number",
        "customer__full_name",
        "customer__phone_number",
    )
    inlines = [InvoiceItemInline]
