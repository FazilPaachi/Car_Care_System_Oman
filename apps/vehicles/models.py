from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.constants import MIN_VEHICLE_YEAR, normalize_registration
from apps.core.models import BaseModel
from apps.customers.models import Customer

from .choices import FuelType, Transmission, VehicleCategory


def validate_max_manufacture_year(value):
    """Ensure manufacture_year is not beyond next calendar year (evaluated at runtime)."""
    max_year = date.today().year + 1
    if value > max_year:
        raise ValidationError(
            f"Ensure this value is less than or equal to {max_year}.",
            code="max_value",
        )


class Vehicle(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="vehicles",
    )

    registration_number = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        help_text="Vehicle registration number",
    )
    plate_code = models.CharField(
        max_length=10,
        blank=True,
        help_text="Optional plate letter code (e.g. A, BB, HH)",
    )
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=50, blank=True)
    variant = models.CharField(max_length=50, blank=True)

    manufacture_year = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(MIN_VEHICLE_YEAR),
            validate_max_manufacture_year,
        ],
        null=True,
        blank=True,
        help_text="Year of manufacture (YYYY)",
    )

    color = models.CharField(
        max_length=30,
        blank=True,
        help_text="Vehicle color",
    )

    category = models.CharField(
        max_length=20,
        choices=VehicleCategory.choices,
        blank=True,
    )

    fuel_type = models.CharField(
        max_length=20,
        choices=FuelType.choices,
        blank=True,
    )

    transmission = models.CharField(
        max_length=20,
        choices=Transmission.choices,
        blank=True,
    )

    odometer_reading = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Current odometer reading (km)",
    )

    chassis_number = models.CharField(max_length=50, blank=True)
    engine_number = models.CharField(max_length=50, blank=True)

    def save(self, *args, **kwargs):
        if self.registration_number:
            self.registration_number = normalize_registration(
                self.registration_number
            )
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["registration_number"]
        verbose_name = "Vehicle"
        verbose_name_plural = "Vehicles"

    def __str__(self):
        return f"{self.registration_number} - {self.make} {self.model}"

    @property
    def display_name(self):
        return f"{self.make} {self.model}"