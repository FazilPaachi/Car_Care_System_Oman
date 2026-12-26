from django.shortcuts import render
from django.utils import timezone

from apps.billing.selectors import get_billing_summary
from apps.customers.models import Customer
from apps.dailyclosing.selectors import compute_daily_summary
from apps.jobcards.choices import JobCardStatus, JobStatus
from apps.jobcards.selectors import (
    get_job_cards,
    get_my_work,
    get_my_work_counts,
)
from apps.vehicles.models import Vehicle


def dashboard(request):
    user = request.user

    if user.is_mechanic:
        counts = get_my_work_counts(user)
        next_tasks = list(get_my_work(user, "")[:6])
        context = {
            "is_mechanic_dashboard": True,
            "my_todo_count": counts[""],
            "my_in_progress_count": counts[JobStatus.IN_PROGRESS.value],
            "my_waiting_count": counts[JobStatus.WAITING_FOR_PARTS.value],
            "my_completed_count": counts[JobStatus.COMPLETED.value],
            "my_next_tasks": next_tasks,
        }
    else:
        today = timezone.localdate()
        all_jobs = get_job_cards()
        recent_jobs = list(all_jobs[:6])
        for job in recent_jobs:
            job.job_status_label = JobCardStatus(job.job_status).label

        billing = get_billing_summary()
        daily_summary = compute_daily_summary(today)

        context = {
            "is_mechanic_dashboard": False,
            "customer_count": Customer.objects.filter(is_active=True).count(),
            "vehicle_count": Vehicle.objects.filter(
                is_active=True,
                customer__is_active=True,
            ).count(),
            "todays_jobs_count": all_jobs.filter(
                created_at__date=today
            ).count(),
            "in_progress_count": all_jobs.filter(
                job_status=JobCardStatus.IN_PROGRESS
            ).count(),
            "completed_jobs_count": all_jobs.filter(
                job_status=JobCardStatus.COMPLETED
            ).count(),
            "total_collected": billing["total_collected"],
            "total_outstanding": billing["total_outstanding"],
            "daily_summary": daily_summary,
            "today": today,
            "recent_jobs": recent_jobs,
        }

    return render(request, "dashboard/dashboard.html", context)