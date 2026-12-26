# Generated manually to replace import-time MaxValueValidator with runtime callable.

import django.core.validators
from django.db import migrations, models

import apps.vehicles.models


class Migration(migrations.Migration):

    dependencies = [
        ("vehicles", "0002_rename_current_kilometers_vehicle_odometer_reading_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="vehicle",
            name="manufacture_year",
            field=models.PositiveSmallIntegerField(
                blank=True,
                help_text="Year of manufacture (YYYY)",
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(1950),
                    apps.vehicles.models.validate_max_manufacture_year,
                ],
            ),
        ),
        migrations.AlterField(
            model_name="vehicle",
            name="odometer_reading",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Current odometer reading (km)",
                null=True,
            ),
        ),
    ]
