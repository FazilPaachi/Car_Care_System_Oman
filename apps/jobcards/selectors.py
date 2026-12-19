from django.db.models import Case, Count, IntegerField, Q, When

from .choices import JobStatus, Priority
from .models import JobCard


def get_job_cards(search=""):
    """
    Return active job cards, most urgent first.

    Order: Urgent, High, Normal, Low. Within the same priority the oldest job
    card comes first, so the longest-waiting job is at the top of its group.

    Each job card is annotated with `total_services` and `completed_services`
    so the list can show progress.

    The search term is matched against the job number, vehicle registration
    number, and the customer's name or phone number.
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
        )
        .order_by("priority_rank", "created_at")
    )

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