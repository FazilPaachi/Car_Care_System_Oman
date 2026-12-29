from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.functions import Length
from django.utils import timezone

from .choices import JobCardStatus, JobStatus
from .models import JobCard, JobCardService, JobCardStatusLog

MAX_ATTEMPTS = 3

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

REMOVABLE_STATUSES = {JobStatus.NOT_ASSIGNED, JobStatus.NOT_STARTED}


def _sync_vehicle_odometer(vehicle, reading):
    """Update vehicle.odometer_reading when a higher check-in reading is recorded."""
    if reading is None:
        return
    if vehicle.odometer_reading is None or reading > vehicle.odometer_reading:
        vehicle.odometer_reading = reading
        vehicle.save(update_fields=["odometer_reading", "updated_at"])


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


def create_job_card(*, vehicle, services, priority, remarks="", odometer_reading=None):
    """
    Create a job card for a vehicle with price-snapshotted service lines and
    sync the vehicle's odometer reading if the new reading is higher.
    """
    for attempt in range(MAX_ATTEMPTS):
        try:
            with transaction.atomic():
                job_card = JobCard.objects.create(
                    job_number=_next_job_number(),
                    customer=vehicle.customer,
                    vehicle=vehicle,
                    priority=priority,
                    odometer_reading=odometer_reading,
                    remarks=remarks,
                )

                JobCardService.objects.bulk_create(
                    [
                        JobCardService(
                            job_card=job_card,
                            service=service,
                            unit_price=service.base_price,
                        )
                        for service in services
                    ]
                )

                _sync_vehicle_odometer(vehicle, odometer_reading)

                return job_card

        except IntegrityError:
            if attempt == MAX_ATTEMPTS - 1:
                raise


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


def update_job_card(*, job_card, services, priority, remarks="", odometer_reading=None):
    """
    Change a job card's priority, odometer reading, remarks, and add / soft-remove
    service lines atomically with row locks.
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
        job_card.odometer_reading = odometer_reading
        job_card.remarks = remarks
        job_card.save(
            update_fields=["priority", "odometer_reading", "remarks", "updated_at"]
        )

        _sync_vehicle_odometer(job_card.vehicle, odometer_reading)

        existing_by_service = {line.service_id: line for line in locked_lines}

        for service_id, line in existing_by_service.items():
            if line.is_active and service_id not in selected_ids:
                line.is_active = False
                line.save(update_fields=["is_active", "updated_at"])

        for service in services:
            existing = existing_by_service.get(service.pk)
            if existing is None:
                JobCardService.objects.create(
                    job_card=job_card,
                    service=service,
                    unit_price=service.base_price,
                )
            elif not existing.is_active:
                existing.is_active = True
                existing.technician = None
                existing.status = JobStatus.NOT_ASSIGNED
                existing.unit_price = service.base_price
                existing.started_at = None
                existing.completed_at = None
                existing.save(
                    update_fields=[
                        "is_active",
                        "technician",
                        "status",
                        "unit_price",
                        "started_at",
                        "completed_at",
                        "updated_at",
                    ]
                )

    return job_card


def assign_technician(line, technician):
    """Assign or unassign a mechanic atomically."""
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
        JobCard.objects.filter(pk=locked.job_card_id).update(updated_at=timezone.now())

    return locked


def allowed_statuses(line, user):
    """Statuses that `user` may move this service line to, as JobStatus values."""
    options = list(TRANSITIONS[line.status])

    if user.can_manage_jobs:
        if line.status == JobStatus.COMPLETED:
            options = [JobStatus.IN_PROGRESS]
        elif line.status == JobStatus.CANCELLED:
            options = [
                JobStatus.NOT_STARTED
                if line.technician_id
                else JobStatus.NOT_ASSIGNED
            ]
    else:
        options = [status for status in options if status != JobStatus.CANCELLED]

    return options


def change_status(line, new_status, user, note=""):
    """Move a service line to `new_status` atomically with audit trail."""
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
        JobCard.objects.filter(pk=locked.job_card_id).update(updated_at=now)

        JobCardStatusLog.objects.create(
            job_card_service=locked,
            from_status=previous_status,
            to_status=new_status,
            changed_by=user if getattr(user, "is_authenticated", False) else None,
            note=note,
        )

    return locked


def cancel_job_card(job_card, user, note=""):
    """Cancel every active, non-completed service line on a job card atomically."""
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

        if cancelled_count:
            JobCard.objects.filter(pk=job_card.pk).update(updated_at=timezone.now())

    return cancelled_count


def overall_status(line_statuses):
    """Work out a job card's overall status from its active service lines."""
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