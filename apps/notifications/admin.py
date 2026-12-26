from django.contrib import admin

from .models import NotificationLog


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "job_card",
        "channel",
        "event",
        "recipient",
        "status",
        "sent_at",
        "created_at",
    )
    list_filter = ("channel", "event", "status", "created_at")
    search_fields = (
        "customer__full_name",
        "recipient",
        "job_card__job_number",
        "message",
    )
