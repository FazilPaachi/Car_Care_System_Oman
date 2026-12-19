from django.db.models import Q

from .models import Vehicle


def get_vehicles(search=""):
    """
    Return active vehicles, optionally filtered by a search term.

    The term is matched against the registration number, make, model and the
    owner's name or phone number.
    """
    queryset = Vehicle.objects.filter(is_active=True).select_related("customer")

    search = (search or "").strip()
    if search:
        # Registration numbers are stored uppercase with no spaces.
        registration = search.replace(" ", "").upper()

        queryset = queryset.filter(
            Q(registration_number__icontains=registration)
            | Q(make__icontains=search)
            | Q(model__icontains=search)
            | Q(customer__full_name__icontains=search)
            | Q(customer__phone_number__icontains=search)
        )

    return queryset