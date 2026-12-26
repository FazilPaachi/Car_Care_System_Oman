# Generated manually to add JobCard.odometer_reading and JobCardService.unit_price.

from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("jobcards", "0003_statuslog_and_constraints"),
    ]

    operations = [
        migrations.AddField(
            model_name="jobcard",
            name="odometer_reading",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Odometer reading at check-in (km)",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="jobcardservice",
            name="unit_price",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0.00"),
                help_text="Price snapshot when added to job card",
                max_digits=10,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.00"))
                ],
            ),
        ),
    ]
