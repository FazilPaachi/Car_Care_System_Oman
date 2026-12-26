from urllib.parse import quote

from django.db import models

from apps.accounts.models import User
from apps.core.models import BaseModel
from apps.customers.models import Customer
from apps.jobcards.models import JobCard


class NotificationChannel(models.TextChoices):
    WHATSAPP = "WHATSAPP", "WhatsApp"
    EMAIL = "EMAIL", "Email"
    SMS = "SMS", "SMS"


class NotificationEvent(models.TextChoices):
    READY_FOR_PICKUP = "READY_FOR_PICKUP", "Ready for Pickup"
    JOB_CREATED = "JOB_CREATED", "Job Card Created"
    INVOICE_READY = "INVOICE_READY", "Invoice Ready"
    CUSTOM = "CUSTOM", "Custom Message"


class NotificationStatus(models.TextChoices):
    SENT = "SENT", "Sent"
    QUEUED = "QUEUED", "Queued"
    FAILED = "FAILED", "Failed"


class NotificationLog(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="notifications",
    )

    job_card = models.ForeignKey(
        JobCard,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )

    channel = models.CharField(
        max_length=15,
        choices=NotificationChannel.choices,
        default=NotificationChannel.WHATSAPP,
    )

    event = models.CharField(
        max_length=25,
        choices=NotificationEvent.choices,
        default=NotificationEvent.READY_FOR_PICKUP,
    )

    recipient = models.CharField(max_length=254)
    subject = models.CharField(max_length=200, blank=True)
    message = models.TextField()

    status = models.CharField(
        max_length=15,
        choices=NotificationStatus.choices,
        default=NotificationStatus.QUEUED,
        db_index=True,
    )

    error_message = models.TextField(blank=True)

    sent_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_notifications",
    )

    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def whatsapp_url(self):
        """Generate a wa.me deep link for zero-config WhatsApp Web sending."""
        if self.channel != NotificationChannel.WHATSAPP:
            return ""
        digits = "".join(ch for ch in self.recipient if ch.isdigit())
        if not digits:
            return ""
        return f"https://wa.me/{digits}?text={quote(self.message)}"

    def __str__(self):
        return f"{self.get_channel_display()} · {self.customer.full_name} ({self.status})"
