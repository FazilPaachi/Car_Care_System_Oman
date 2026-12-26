from django.core.validators import RegexValidator
from django.db import models

from apps.core.constants import PHONE_ERROR_MESSAGE, PHONE_REGEX, normalize_phone
from apps.core.models import BaseModel

phone_validator = RegexValidator(
    regex=PHONE_REGEX,
    message=PHONE_ERROR_MESSAGE,
)


class Customer(BaseModel):
    full_name = models.CharField(max_length=100, db_index=True)
    phone_number = models.CharField(
        max_length=15,
        unique=True,
        null=True,
        blank=True,
        validators=[phone_validator],
    )
    email = models.EmailField(blank=True)
    address = models.TextField(max_length=255, blank=True)

    def save(self, *args, **kwargs):
        cleaned = normalize_phone(self.phone_number) if self.phone_number else ""
        self.phone_number = cleaned or None
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["full_name"]
        verbose_name = "Customer"
        verbose_name_plural = "Customers"

    def __str__(self):
        return f"{self.full_name} - {self.phone_number}" if self.phone_number else self.full_name