# Generated manually to sync phone_number validator message with models.py.

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("customers", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="customer",
            name="phone_number",
            field=models.CharField(
                max_length=15,
                unique=True,
                validators=[
                    django.core.validators.RegexValidator(
                        message="Enter a valid phone number (8–15 digits, optional leading +).",
                        regex="^\\+?[0-9]{8,15}$",
                    )
                ],
            ),
        ),
    ]
