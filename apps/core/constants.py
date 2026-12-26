import re

DEFAULT_PAGE_SIZE = 20

MIN_VEHICLE_YEAR = 1950

PHONE_REGEX = r"^\+?[0-9]{8,15}$"
PHONE_ERROR_MESSAGE = "Enter a valid phone number (8–15 digits, optional leading +)."


def normalize_phone(value):
    """Strip spaces, hyphens, and parentheses while preserving an optional leading +."""
    cleaned = re.sub(r"[\s\-()]+", "", (value or "").strip())
    return cleaned


def normalize_registration(value):
    """Normalize a vehicle registration number to uppercase with no spaces."""
    return (value or "").replace(" ", "").strip().upper()
