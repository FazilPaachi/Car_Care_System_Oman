from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.utils import timezone

from apps.core.currency import format_money

from .models import (
    NotificationChannel,
    NotificationEvent,
    NotificationLog,
    NotificationStatus,
)


def build_default_message(job_card, event):
    """Build a friendly, workshop-ready customer notification subject and body."""
    customer_name = job_card.customer.full_name
    reg = job_card.vehicle.registration_number
    vehicle_label = f"{job_card.vehicle.make} {job_card.vehicle.model}".strip()
    job_no = job_card.job_number
    workshop_name = getattr(settings, "WORKSHOP_NAME", "Car Care Centre")

    invoice = getattr(job_card, "invoice", None)

    if event == NotificationEvent.READY_FOR_PICKUP:
        subject = f"Your vehicle {reg} is ready for pickup ({job_no})"
        amount_note = (
            f" Total amount: {format_money(invoice.total_amount)} (Balance due: {format_money(invoice.balance_due)})."
            if invoice
            else ""
        )
        body = (
            f"Hello {customer_name}, your {vehicle_label} ({reg}) "
            f"under job card {job_no} is ready for pickup.{amount_note} "
            f"Thank you for choosing {workshop_name}!"
        )
    elif event == NotificationEvent.INVOICE_READY:
        subject = f"Invoice ready for {reg} ({job_no})"
        if invoice:
            body = (
                f"Hello {customer_name}, invoice {invoice.invoice_number} "
                f"for your {vehicle_label} ({reg}) is ready. "
                f"Total: {format_money(invoice.total_amount)}, Balance due: {format_money(invoice.balance_due)}."
            )
        else:
            body = (
                f"Hello {customer_name}, billing details for your {vehicle_label} "
                f"({reg}, job card {job_no}) are ready. Please contact our desk."
            )
    elif event == NotificationEvent.JOB_CREATED:
        subject = f"Job card {job_no} opened for {reg}"
        body = (
            f"Hello {customer_name}, we have checked in your {vehicle_label} ({reg}) "
            f"under job card {job_no}. We will notify you as soon as service is complete."
        )
    else:
        subject = f"Update regarding {reg} ({job_no})"
        body = f"Hello {customer_name}, here is an update for your {vehicle_label} ({reg}, job card {job_no}): "

    return subject, body


def send_notification(
    *,
    job_card,
    channel,
    event,
    sent_by,
    subject="",
    message="",
):
    """
    Send an email notification immediately via Django's email backend, or log a
    WhatsApp / SMS message for one-click WhatsApp Web launch / future provider hooks.
    """
    customer = job_card.customer

    if channel == NotificationChannel.EMAIL:
        recipient = (customer.email or "").strip()
        if not recipient:
            raise ValidationError(
                f"{customer.full_name} does not have an email address on file."
            )
    else:
        recipient = (customer.phone_number or "").strip()
        if not recipient:
            raise ValidationError(
                f"{customer.full_name} does not have a phone number on file."
            )

    default_subject, default_body = build_default_message(job_card, event)
    final_subject = (subject or default_subject).strip()
    final_message = (message or default_body).strip()

    log = NotificationLog(
        customer=customer,
        job_card=job_card,
        channel=channel,
        event=event,
        recipient=recipient,
        subject=final_subject if channel == NotificationChannel.EMAIL else "",
        message=final_message,
        sent_by=sent_by if getattr(sent_by, "is_authenticated", False) else None,
    )

    if channel == NotificationChannel.EMAIL:
        try:
            send_mail(
                subject=final_subject,
                message=final_message,
                from_email=getattr(
                    settings, "DEFAULT_FROM_EMAIL", "no-reply@garageos.local"
                ),
                recipient_list=[recipient],
                fail_silently=False,
            )
        except Exception as exc:
            log.status = NotificationStatus.FAILED
            log.error_message = str(exc)
        else:
            log.status = NotificationStatus.SENT
            log.sent_at = timezone.now()
    else:
        # WhatsApp & SMS are queued cleanly (WhatsApp offers instant wa.me launch).
        log.status = NotificationStatus.QUEUED

    log.save()
    return log
