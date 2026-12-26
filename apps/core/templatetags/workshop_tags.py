from django import template

from apps.core.currency import format_money, get_currency_decimals, quantize_money

register = template.Library()


@register.filter(name="money")
def money_filter(value):
    """Format a decimal amount with the configured currency symbol and precision."""
    if value in (None, ""):
        return format_money(0)
    return format_money(value)


@register.filter(name="money_plain")
def money_plain_filter(value):
    """Format a decimal amount to configured decimal places without currency symbol."""
    decimals = get_currency_decimals()
    return f"{quantize_money(value):.{decimals}f}"


@register.simple_tag
def abs_money(value):
    """Format the absolute value of a decimal amount using configured currency."""
    return format_money(abs(quantize_money(value)))
