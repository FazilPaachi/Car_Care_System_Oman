# Generated manually to add base_price to Service.

from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("services", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="service",
            name="base_price",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0.00"),
                help_text="Standard service charge (INR)",
                max_digits=10,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.00"))
                ],
            ),
        ),
    ]
