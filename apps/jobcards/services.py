from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.functions import Length
from django.utils import timezone

from .choices import JobCardStatus, JobStatus
from .models import JobCard, JobCardService, JobCardStatusLog

MAX_ATTEMPTS = 3

# Where a service can go next. Completed and Cancelled are final for mechanics;
# staff (admin / manager / receptionist) can reopen them, see allowed_statuses().
TRANSITIONS = {
    JobStatus.NOT_ASSIGNED: [JobStatus.CANCELLED],
    JobStatus.NOT_STARTED: [JobStatus.IN_PROGRESS, JobStatus.CANCELLED],
    JobStatus.IN_PROGRESS: [
        JobStatus.WAITING_FOR_PARTS,
        JobStatus.COMPLETED,
        JobStatus.CANCELLED,
    ],
    JobStatus.WAITING_FOR_PARTS: [JobStatus.IN_PROGRESS, JobStatus.CANCELLED],
    JobStatus.COMPLETED: [],
    JobStatus.CANCELLED: [],
}

# A service can only be removed from a job card before any work has started.
REMOVABLE_STATUSES = {JobStatus.NOT_ASSIGNED, JobStatus.NOT_STARTED}


# ---------------------------------------------------------------------------
# Creating job cards
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Editing job cards
# ---------------------------------------------------------------------------

def _blocked_names(lines, selected_ids):
    return [
        line.service.name
        for line in lines
        if line.is_active
        and line.service_id not in selected_ids
        and line.status not in REMOVABLE_STATUSES
    ]


def blocked_removals(job_card, services):
    """
    Names of active services that would be removed by saving `services`, but
    can't be because work on them has already started (or finished / cancelled).
    """
    selected_ids = {service.pk for service in services}
    lines = job_card.services.filter(is_active=True).select_related("service")
    return _blocked_names(lines, selected_ids)


def update_job_card(*, job_card, services, priority, remarks=""):
    """
    Change a job card's priority and remarks, and add / soft-remove service lines.

    Locked inside a single transaction so a mechanic starting a service cannot
    race with a receptionist removing that service.
    """
    selected_ids = {service.pk for service in services}

    with transaction.atomic():
        locked_lines = list(
            JobCardService.objects.select_for_update()
            .select_related("service")
            .filter(job_card=job_card)
        )

        blocked = _blocked_names(locked_lines, selected_ids)
        if blocked:
            raise ValidationError(
                "Work has already started on: " + ", ".join(blocked)
            )

        job_card.priority = priority
        job_card.remarks = remarks
        job_card.save(update_fields=["priority", "remarks", "updated_at"])

        existing_by_service = {line.service_id: line for line in locked_lines}

        for service_id, line in existing_by_service.items():
            if line.is_active and service_id not in selected_ids:
                # Soft-delete to stay consistent with BaseModel convention.
                line.is_active = False
                line.save(update_fields=["is_active", "updated_at"])

        for service in services:
            existing = existing_by_service.get(service.pk)
            if existing is None:
                JobCardService.objects.create(
                    job_card=job_card,
                    service=service,
                )
            elif not existing.is_active:
                existing.is_active = True
                existing.technician = None
                existing.status = JobStatus.NOT_ASSIGNED
                existing.started_at = None
                existing.completed_at = None
                existing.save(
                    update_fields=[
                        "is_active",
                        "technician",
                        "status",
                        "started_at",
                        "completed_at",
                        "updated_at",
                    ]
                )

    return job_card


# ---------------------------------------------------------------------------
# Assigning mechanics
# ---------------------------------------------------------------------------

def assign_technician(line, technician):
    """
    Assign (or, with technician=None, unassign) the mechanic for a service.

    Assigning moves a Not Assigned service to Not Started. Unassigning is only
    possible before work starts. Once work has started the service can be
    handed to a different mechanic, but not left without one.
    """
    with transaction.atomic():
        locked = JobCardService.objects.select_for_update().get(
            pk=line.pk,
            is_active=True,
        )

        if locked.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
            raise ValidationError(
                "The mechanic can't be changed on a completed or cancelled service."
            )

        if technician is None:
            if locked.status in (
                JobStatus.IN_PROGRESS,
                JobStatus.WAITING_FOR_PARTS,
            ):
                raise ValidationError(
                    "Work has already started. Assign a different mechanic instead."
                )
            locked.technician = None
            locked.status = JobStatus.NOT_ASSIGNED
        else:
            locked.technician = technician
            if locked.status == JobStatus.NOT_ASSIGNED:
                locked.status = JobStatus.NOT_STARTED

        locked.save(update_fields=["technician", "status", "updated_at"])

    return locked


# ---------------------------------------------------------------------------
# Changing status
# ---------------------------------------------------------------------------

def allowed_statuses(line, user):
    """
    Statuses that `user` may move this service line to, as JobStatus values.
    """
    options = list(TRANSITIONS[line.status])

    if user.can_manage_jobs:
        # Staff can reopen finished work.
        if line.status == JobStatus.COMPLETED:
            options = [JobStatus.IN_PROGRESS]
        elif line.status == JobStatus.CANCELLED:
            options = [
                JobStatus.NOT_STARTED
                if line.technician_id
                else JobStatus.NOT_ASSIGNED
            ]
    else:
        # Only staff can cancel a service.
        options = [status for status in options if status != JobStatus.CANCELLED]

    return options


def change_status(line, new_status, user, note=""):
    """
    Move a service line to `new_status` atomically, maintaining timestamps and
    appending an audit record to JobCardStatusLog without overwriting remarks.
    """
    note = (note or "").strip()

    with transaction.atomic():
        locked = JobCardService.objects.select_for_update().get(
            pk=line.pk,
            is_active=True,
        )

        if new_status not in allowed_statuses(locked, user):
            raise ValidationError(
                f"A service that is {locked.get_status_display()} can't be changed "
                f"to {JobStatus(new_status).label}."
            )

        previous_status = locked.status
        now = timezone.now()

        locked.status = new_status

        if new_status in (JobStatus.NOT_ASSIGNED, JobStatus.NOT_STARTED):
            # Reopened cancelled line resets start/finish timestamps cleanly.
            locked.started_at = None
            locked.completed_at = None
        elif new_status == JobStatus.IN_PROGRESS and locked.started_at is None:
            locked.started_at = now
            locked.completed_at = None
        elif new_status == JobStatus.COMPLETED:
            locked.completed_at = now
        else:
            locked.completed_at = None

        locked.save(
            update_fields=["status", "started_at", "completed_at", "updated_at"]
        )

        JobCardStatusLog.objects.create(
            job_card_service=locked,
            from_status=previous_status,
            to_status=new_status,
            changed_by=user if getattr(user, "is_authenticated", False) else None,
            note=note,
        )

    return locked


def cancel_job_card(job_card, user, note=""):
    """
    Cancel every active, non-completed service line on a job card atomically.

    Returns the number of service lines cancelled.
    """
    if not user.can_manage_jobs:
        raise ValidationError("Only staff can cancel a job card.")

    note = (note or "").strip()
    cancelled_count = 0

    with transaction.atomic():
        lines = list(
            JobCardService.objects.select_for_update().filter(
                job_card=job_card,
                is_active=True,
            )
        )

        for line in lines:
            if line.status in (JobStatus.COMPLETED, JobStatus.CANCELLED):
                continue

            previous_status = line.status
            line.status = JobStatus.CANCELLED
            line.completed_at = None
            line.save(update_fields=["status", "completed_at", "updated_at"])

            JobCardStatusLog.objects.create(
                job_card_service=line,
                from_status=previous_status,
                to_status=JobStatus.CANCELLED,
                changed_by=user,
                note=note or "Job card cancelled.",
            )
            cancelled_count += 1

    return cancelled_count


def overall_status(line_statuses):
    """
    Work out a job card's overall status from the statuses of its active service lines.

    - Cancelled:    every service is cancelled
    - Completed:    every service that isn't cancelled is completed
    - In Progress:  some work has started or finished, but not all
    - Not Started:  nothing has started yet (including unassigned services)

    The same rules are applied in the database in selectors.get_job_cards(),
    so the list filter and the badge on the detail page always agree.
    """
    statuses = list(line_statuses)

    total = len(statuses)
    cancelled = statuses.count(JobStatus.CANCELLED)
    completed = statuses.count(JobStatus.COMPLETED)
    working = statuses.count(JobStatus.IN_PROGRESS) + statuses.count(
        JobStatus.WAITING_FOR_PARTS
    )

    if total and cancelled == total:
        return JobCardStatus.CANCELLED

    if completed and completed + cancelled == total:
        return JobCardStatus.COMPLETED

    if working or completed:
        return JobCardStatus.IN_PROGRESS

    return JobCardStatus.NOT_STARTED