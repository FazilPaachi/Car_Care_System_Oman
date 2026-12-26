from django.contrib import admin

from .models import JobCard, JobCardService, JobCardStatusLog


class JobCardServiceInline(admin.TabularInline):
    model = JobCardService
    extra = 1


@admin.register(JobCard)
class JobCardAdmin(admin.ModelAdmin):
    list_display = (
        "job_number",
        "customer",
        "vehicle",
        "priority",
        "odometer_reading",
        "is_active",
        "created_at",
    )
    list_filter = ("priority", "is_active", "created_at")
    search_fields = (
        "job_number",
        "customer__full_name",
        "customer__phone_number",
        "vehicle__registration_number",
    )
    inlines = [JobCardServiceInline]


@admin.register(JobCardStatusLog)
class JobCardStatusLogAdmin(admin.ModelAdmin):
    list_display = (
        "job_card_service",
        "from_status",
        "to_status",
        "changed_by",
        "created_at",
    )
    list_filter = ("from_status", "to_status", "created_at")
    search_fields = (
        "job_card_service__job_card__job_number",
        "job_card_service__service__name",
        "note",
    )
    readonly_fields = (
        "job_card_service",
        "from_status",
        "to_status",
        "changed_by",
        "note",
        "created_at",
    )