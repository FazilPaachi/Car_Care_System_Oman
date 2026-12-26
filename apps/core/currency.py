from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings


def get_currency_decimals():
    return int(getattr(settings, "CURRENCY_DECIMALS", 3))


def get_currency_symbol():
    return getattr(settings, "CURRENCY_SYMBOL", "OMR")


def get_currency_code():
    return getattr(settings, "CURRENCY_CODE", "OMR")


def get_tax_label():
    return getattr(settings, "TAX_LABEL", "VAT")


def get_default_tax_rate():
    raw = getattr(settings, "DEFAULT_TAX_RATE", Decimal("5.00"))
    return Decimal(str(raw))


def is_tax_split_enabled():
    return bool(getattr(settings, "TAX_SPLIT_CGST_SGST", False))


def money_quant():
    decimals = get_currency_decimals()
    return Decimal("1").scaleb(-decimals)


def money_input_step():
    return str(money_quant())


def quantize_money(amount):
    if amount is None:
        return Decimal("0").quantize(money_quant())
    return Decimal(str(amount)).quantize(money_quant(), rounding=ROUND_HALF_UP)


def format_money(amount):
    """Format a monetary amount using the configured currency symbol and decimals."""
    value = quantize_money(amount)
    decimals = get_currency_decimals()
    symbol = get_currency_symbol()
    formatted = f"{value:,.{decimals}f}"
    if len(symbol) == 1:
        return f"{symbol}{formatted}"
    return f"{formatted} {symbol}"
