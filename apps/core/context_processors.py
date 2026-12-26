from django.conf import settings

from .currency import (
    get_currency_code,
    get_currency_decimals,
    get_currency_symbol,
    get_default_tax_rate,
    get_tax_label,
    is_tax_split_enabled,
    money_input_step,
)


def workshop_settings(request):
    """Expose workshop branding, currency, and tax config to every template."""
    return {
        "workshop": {
            "name": getattr(settings, "WORKSHOP_NAME", "Car Care Centre"),
            "currency_code": get_currency_code(),
            "currency_symbol": get_currency_symbol(),
            "decimals": get_currency_decimals(),
            "input_step": money_input_step(),
            "tax_label": get_tax_label(),
            "default_tax_rate": get_default_tax_rate(),
            "tax_split": is_tax_split_enabled(),
        }
    }
