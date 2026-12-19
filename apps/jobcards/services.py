from django.db import IntegrityError, transaction
from django.db.models.functions import Length
from django.utils import timezone

from .models import JobCard, JobCardService

MAX_ATTEMPTS = 3


def _next_job_number():
    """
    Build the next job number for the current year, e.g. JC-2026-0001.

    Must run inside a transaction. The latest job card of the year is locked
    so two receptionists saving at the same moment don't get the same number.
    """
    prefix = f"JC-{timezone.localdate().year}-"

    last = (
        JobCard.objects.select_for_update()
        .filter(job_number__startswith=prefix)
        .order_by(Length("job_number").desc(), "-job_number")
        .first()
    )

    sequence = int(last.job_number.rsplit("-", 1)[1]) + 1 if last else 1

    return f"{prefix}{sequence:04d}"


def create_job_card(*, vehicle, services, priority, remarks=""):
    """
    Create a job card for a vehicle with one line per selected service.
    """
    for attempt in range(MAX_ATTEMPTS):
        try:
            with transaction.atomic():
                job_card = JobCard.objects.create(
                    job_number=_next_job_number(),
                    customer=vehicle.customer,
                    vehicle=vehicle,
                    priority=priority,
                    remarks=remarks,
                )

                JobCardService.objects.bulk_create(
                    [
                        JobCardService(job_card=job_card, service=service)
                        for service in services
                    ]
                )

                return job_card

        except IntegrityError:
            # Another job card took the same number; try again.
            if attempt == MAX_ATTEMPTS - 1:
                raise