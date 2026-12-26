from django.db.models import Prefetch, Q

from apps.core.constants import normalize_registration
from apps.vehicles.models import Vehicle

from .models import Customer


def get_customers(search=""):
    """
    Return active customers, optionally filtered by a search term.

    The term is matched against the customer's name, phone number and the
    registration number of any of their active vehicles.
    """
    queryset = Customer.objects.filter(is_active=True).prefetch_related(
        Prefetch(
            "vehicles",
            queryset=Vehicle.objects.filter(is_active=True),
        )
    )

    search = (search or "").strip()
    if search:
        registration = normalize_registration(search)

        queryset = queryset.filter(
            Q(full_name__icontains=search)
            | Q(phone_number__icontains=search)
            | Q(
                vehicles__is_active=True,
                vehicles__registration_number__icontains=registration,
            )
        ).distinct()

    return queryset