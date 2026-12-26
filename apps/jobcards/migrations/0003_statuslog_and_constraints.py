# Generated manually to replace unique_together with UniqueConstraint and add JobCardStatusLog.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("jobcards", "0002_alter_jobcardservice_status"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="jobcardservice",
            unique_together=set(),
        ),
        migrations.AddConstraint(
            model_name="jobcardservice",
            constraint=models.UniqueConstraint(
                fields=("job_card", "service"),
                name="unique_jobcard_service",
            ),
        ),
        migrations.CreateModel(
            name="JobCardStatusLog",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                (
                    "from_status",
                    models.CharField(
                        choices=[
                            ("NOT_ASSIGNED", "Not Assigned"),
                            ("NOT_STARTED", "Not Started"),
                            ("IN_PROGRESS", "In Progress"),
                            ("WAITING_FOR_PARTS", "Waiting for Parts"),
                            ("COMPLETED", "Completed"),
                            ("CANCELLED", "Cancelled"),
                        ],
                        max_length=25,
                    ),
                ),
                (
                    "to_status",
                    models.CharField(
                        choices=[
                            ("NOT_ASSIGNED", "Not Assigned"),
                            ("NOT_STARTED", "Not Started"),
                            ("IN_PROGRESS", "In Progress"),
                            ("WAITING_FOR_PARTS", "Waiting for Parts"),
                            ("COMPLETED", "Completed"),
                            ("CANCELLED", "Cancelled"),
                        ],
                        max_length=25,
                    ),
                ),
                ("note", models.TextField(blank=True)),
                (
                    "changed_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="job_status_changes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "job_card_service",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="status_logs",
                        to="jobcards.jobcardservice",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
    ]
