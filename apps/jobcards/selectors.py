from django.db.models import (
    Case,
    CharField,
    Count,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Q,
    Value,
    When,
)

from apps.accounts.models import User

from .choices import JobCardStatus, JobStatus, Priority
from .models import JobCard, JobCardService


def get_mechanics():
    """Active users with the Mechanic role, for the assignment dropdown."""
    return User.objects.filter(
        role=User.Roles.MECHANIC,
        is_active=True,
    ).order_by("first_name", "username")


def get_job_cards(
    search="",
    user=None,
    status="",
    date_from=None,
    date_to=None,
):
    """
    Return active job cards, most urgent first.

    Order: Urgent, High, Normal, Low. Within the same priority the oldest job
    card comes first, so the longest-waiting job is at the top of its group.

    Each job card is annotated with:
      - total_services / completed_services, to show progress
      - job_status, the overall status worked out from its services
        (same rules as services.overall_status)

    Filters (all optional):
      - search:    job number, vehicle registration, customer name or phone
      - status:    a JobCardStatus value
      - date_from: job cards created on or after this date
      - date_to:   job cards created on or before this date (whole day)
      - user:      if a mechanic, only job cards with a service assigned to them
    """
    priority_rank = Case(
        When(priority=Priority.URGENT, then=0),
        When(priority=Priority.HIGH, then=1),
        When(priority=Priority.NORMAL, then=2),
        When(priority=Priority.LOW, then=3),
        default=4,
        output_field=IntegerField(),
    )

    queryset = (
        JobCard.objects.filter(is_active=True)
        .select_related("customer", "vehicle")
        .annotate(
            priority_rank=priority_rank,
            total_services=Count("services", distinct=True),
            completed_services=Count(
                "services",
                filter=Q(services__status=JobStatus.COMPLETED),
                distinct=True,
            ),
            cancelled_services=Count(
                "services",
                filter=Q(services__status=JobStatus.CANCELLED),
                distinct=True,
            ),
            working_services=Count(
                "services",
                filter=Q(
                    services__status__in=[
                        JobStatus.IN_PROGRESS,
                        JobStatus.WAITING_FOR_PARTS,
                    ]
                ),
                distinct=True,
            ),
        )
        .annotate(
            job_status=Case(
                When(
                    Q(total_services__gt=0)
                    & Q(cancelled_services=F("total_services")),
                    then=Value(JobCardStatus.CANCELLED),
                ),
                When(
                    Q(completed_services__gt=0)
                    & Q(
                        total_services=F("completed_services")
                        + F("cancelled_services")
                    ),
                    then=Value(JobCardStatus.COMPLETED),
                ),
                When(
                    Q(working_services__gt=0) | Q(completed_services__gt=0),
                    then=Value(JobCardStatus.IN_PROGRESS),
                ),
                default=Value(JobCardStatus.NOT_STARTED),
                output_field=CharField(),
            )
        )
        .order_by("priority_rank", "created_at")
    )

    if user is not None and getattr(user, "is_mechanic", False):
        queryset = queryset.filter(
            Exists(
                JobCardService.objects.filter(
                    job_card=OuterRef("pk"),
                    technician=user,
                )
            )
        )

    if status in JobCardStatus.values:
        queryset = queryset.filter(job_status=status)

    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)

    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)

    search = (search or "").strip()
    if search:
        # Registration numbers are stored uppercase with no spaces.
        registration = search.replace(" ", "").upper()

        queryset = queryset.filter(
            Q(job_number__icontains=search)
            | Q(vehicle__registration_number__icontains=registration)
            | Q(customer__full_name__icontains=search)
            | Q(customer__phone_number__icontains=search)
        )

    return queryset


# Statuses that still need a mechanic's attention.
ACTIVE_WORK_STATUSES = [
    JobStatus.NOT_STARTED,
    JobStatus.IN_PROGRESS,
    JobStatus.WAITING_FOR_PARTS,
]


def get_my_work(user, status=""):
    """
    The individual services assigned to `user`, most urgent job first.

    status:
      ""     - work still to do (Not Started, In Progress, Waiting for Parts)
      "ALL"  - everything assigned to them
      other  - one JobStatus value
    """
    queryset = (
        JobCardService.objects.filter(
            technician=user,
            job_card__is_active=True,
        )
        .select_related(
            "job_card",
            "job_card__vehicle",
            "job_card__customer",
            "service",
        )
        .annotate(
            priority_rank=Case(
                When(job_card__priority=Priority.URGENT, then=0),
                When(job_card__priority=Priority.HIGH, then=1),
                When(job_card__priority=Priority.NORMAL, then=2),
                When(job_card__priority=Priority.LOW, then=3),
                default=4,
                output_field=IntegerField(),
            )
        )
        .order_by("priority_rank", "job_card__created_at", "created_at")
    )

    if status == "ALL":
        return queryset

    if status in JobStatus.values:
        return queryset.filter(status=status)

    return queryset.filter(status__in=ACTIVE_WORK_STATUSES)


def get_my_work_counts(user):
    """How many services are assigned to `user`, per tab on the My Work page."""
    lines = JobCardService.objects.filter(
        technician=user,
        job_card__is_active=True,
    )

    counts = {
        "": lines.filter(status__in=ACTIVE_WORK_STATUSES).count(),
        "ALL": lines.count(),
    }

    for value in (
        JobStatus.NOT_STARTED,
        JobStatus.IN_PROGRESS,
        JobStatus.WAITING_FOR_PARTS,
        JobStatus.COMPLETED,
    ):
        counts[value.value] = lines.filter(status=value).count()

    return counts