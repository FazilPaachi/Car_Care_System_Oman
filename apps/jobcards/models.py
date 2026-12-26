from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.accounts.models import User
from apps.core.models import BaseModel
from apps.customers.models import Customer
from apps.services.models import Service
from apps.vehicles.models import Vehicle

from .choices import JobStatus, Priority


class JobCard(BaseModel):
    job_number = models.CharField(
        max_length=20,
        unique=True,
    )

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="job_cards",
    )

    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.PROTECT,
        related_name="job_cards",
    )

    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )

    odometer_reading = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Odometer reading at check-in (km)",
    )

    remarks = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        if (
            self.vehicle_id
            and self.customer_id
            and self.vehicle.customer_id != self.customer_id
        ):
            raise ValidationError(
                {"vehicle": "Selected vehicle does not belong to this customer."}
            )

    def __str__(self):
        return self.job_number


class JobCardService(BaseModel):
    job_card = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name="services",
    )

    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
    )

    technician = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"role": User.Roles.MECHANIC},
    )

    status = models.CharField(
        max_length=25,
        choices=JobStatus.choices,
        default=JobStatus.NOT_ASSIGNED,
    )

    unit_price = models.DecimalField(
        max_digits=11,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Price snapshot when added to job card",
    )

    remarks = models.TextField(blank=True)

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["job_card", "service"],
                name="unique_jobcard_service",
            )
        ]

    def __str__(self):
        return f"{self.job_card.job_number} - {self.service.name}"


class JobCardStatusLog(BaseModel):
    """Audit trail capturing every status transition on a JobCardService line."""

    job_card_service = models.ForeignKey(
        JobCardService,
        on_delete=models.CASCADE,
        related_name="status_logs",
    )

    from_status = models.CharField(
        max_length=25,
        choices=JobStatus.choices,
    )

    to_status = models.CharField(
        max_length=25,
        choices=JobStatus.choices,
    )

    changed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="job_status_changes",
    )

    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.job_card_service} "
            f"({self.from_status} → {self.to_status})"
        )