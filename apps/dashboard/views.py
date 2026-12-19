from django.shortcuts import render
from django.utils import timezone

from apps.customers.models import Customer
from apps.jobcards.models import JobCard
from apps.vehicles.models import Vehicle


def dashboard(request):
    context = {
        "customer_count": Customer.objects.filter(is_active=True).count(),
        "vehicle_count": Vehicle.objects.filter(is_active=True).count(),
        "todays_jobs_count": JobCard.objects.filter(
            is_active=True,
            created_at__date=timezone.localdate(),
        ).count(),
    }

    return render(request, "dashboard/dashboard.html", context)