from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel


class Service(BaseModel):
    name = models.CharField(
        max_length=100,
        unique=True,
    )

    description = models.TextField(
        blank=True,
    )

    estimated_duration = models.PositiveIntegerField(
        default=30,
        help_text="Estimated duration in minutes",
    )

    base_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Standard service charge (INR)",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name