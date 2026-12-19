from django.db.models import Q

from .models import Customer


def get_customers(search=""):
    """
    Return active customers, optionally filtered by a search term.

    The term is matched against the customer's name, phone number and the
    registration number of any of their vehicles.
    """
    queryset = Customer.objects.filter(is_active=True).prefetch_related("vehicles")

    search = (search or "").strip()
    if search:
        # Vehicle registration numbers are stored uppercase with no spaces.
        registration = search.replace(" ", "").upper()

        queryset = queryset.filter(
            Q(full_name__icontains=search)
            | Q(phone_number__icontains=search)
            | Q(vehicles__registration_number__icontains=registration)
        ).distinct()

    return queryset