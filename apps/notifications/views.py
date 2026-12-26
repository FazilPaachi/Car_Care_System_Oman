from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.jobcards.models import JobCard

from .forms import SendNotificationForm
from .models import NotificationChannel, NotificationLog, NotificationStatus
from .services import send_notification


class NotificationListView(StaffRequiredMixin, ListView):
    model = NotificationLog
    template_name = "notifications/notification_list.html"
    context_object_name = "notifications"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        queryset = NotificationLog.objects.select_related(
            "customer",
            "job_card",
            "job_card__vehicle",
            "sent_by",
        )
        channel = self.request.GET.get("channel", "")
        status = self.request.GET.get("status", "")

        if channel in NotificationChannel.values:
            queryset = queryset.filter(channel=channel)
        if status in NotificationStatus.values:
            queryset = queryset.filter(status=status)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["current_channel"] = self.request.GET.get("channel", "")
        context["current_status"] = self.request.GET.get("status", "")
        context["channel_choices"] = NotificationChannel.choices
        context["status_choices"] = NotificationStatus.choices
        return context


class SendJobCardNotificationView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, job_card_pk):
        job_card = get_object_or_404(
            JobCard.objects.select_related("customer", "vehicle"),
            pk=job_card_pk,
            is_active=True,
        )
        form = SendNotificationForm(request.POST)

        if form.is_valid():
            try:
                log = send_notification(
                    job_card=job_card,
                    channel=form.cleaned_data["channel"],
                    event=form.cleaned_data["event"],
                    sent_by=request.user,
                    subject=form.cleaned_data["subject"],
                    message=form.cleaned_data["message"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                if log.status == NotificationStatus.FAILED:
                    messages.error(
                        request,
                        f"Email delivery failed: {log.error_message}",
                    )
                elif log.channel == NotificationChannel.EMAIL:
                    messages.success(
                        request,
                        f"Email sent to {log.recipient}.",
                    )
                else:
                    messages.success(
                        request,
                        f"{log.get_channel_display()} notification logged for {job_card.customer.full_name}.",
                    )
        else:
            messages.error(request, "Please select a valid notification channel and event.")

        return redirect("jobcards:detail", pk=job_card.pk)
