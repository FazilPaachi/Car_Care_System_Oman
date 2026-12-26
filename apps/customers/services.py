from django.core.exceptions import ValidationError
from django.db import transaction

from apps.jobcards.choices import JobStatus
from apps.jobcards.models import JobCardService


def deactivate_customer(customer):
    """
    Soft-delete a customer if they have no active open job card services.
    """
    has_open_work = JobCardService.objects.filter(
        job_card__customer=customer,
        job_card__is_active=True,
        is_active=True,
        status__in=[
            JobStatus.NOT_ASSIGNED,
            JobStatus.NOT_STARTED,
            JobStatus.IN_PROGRESS,
            JobStatus.WAITING_FOR_PARTS,
        ],
    ).exists()

    if has_open_work:
        raise ValidationError(
            "This customer still has open job cards. Complete or cancel them before archiving."
        )

    with transaction.atomic():
        customer.is_active = False
        customer.save(update_fields=["is_active", "updated_at"])

    return customer
