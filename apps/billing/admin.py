from django.contrib import admin

from .models import Invoice, InvoiceItem, Payment


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    readonly_fields = ("line_total",)


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = ("paid_at", "recorded_by")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "external_bill_no",
        "sale_type",
        "sale_date",
        "display_customer",
        "total_amount",
        "amount_paid",
        "payment_status",
        "is_internal_garage",
    )
    list_filter = ("sale_type", "payment_status", "is_internal_garage", "sale_date")
    search_fields = (
        "invoice_number",
        "external_bill_no",
        "job_card__job_number",
        "customer__full_name",
        "customer__phone_number",
        "vehicle_plate",
        "contact_phone",
    )
    inlines = [InvoiceItemInline, PaymentInline]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "invoice",
        "payment_date",
        "payment_method",
        "amount",
        "reference",
        "recorded_by",
        "is_active",
    )
    list_filter = ("payment_method", "payment_date", "is_active")
    search_fields = ("invoice__invoice_number", "invoice__external_bill_no", "reference")
