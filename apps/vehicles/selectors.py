from django.db.models import Q

from apps.core.constants import normalize_registration

from .models import Vehicle


def get_vehicles(search=""):
    """
    Return active vehicles belonging to active customers, optionally filtered.

    The term is matched against the registration number, make, model and the
    owner's name or phone number.
    """
    queryset = Vehicle.objects.filter(
        is_active=True,
        customer__is_active=True,
    ).select_related("customer")

    search = (search or "").strip()
    if search:
        registration = normalize_registration(search)

        queryset = queryset.filter(
            Q(registration_number__icontains=registration)
            | Q(make__icontains=search)
            | Q(model__icontains=search)
            | Q(customer__full_name__icontains=search)
            | Q(customer__phone_number__icontains=search)
        )

    return queryset