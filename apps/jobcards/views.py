import hashlib
import json
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Exists, Max, OuterRef, Prefetch, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import DetailView, FormView, ListView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.vehicles.models import Vehicle

from .choices import JobCardStatus, JobStatus
from .exports import build_job_cards_workbook
from .forms import (
    AssignMechanicForm,
    JobCardEditForm,
    JobCardFilterForm,
    JobCardForm,
    StatusForm,
)
from .models import JobCard, JobCardService, JobCardStatusLog
from .selectors import (
    get_job_cards,
    get_mechanics,
    get_my_work,
    get_my_work_counts,
)
from .services import (
    allowed_statuses,
    assign_technician,
    cancel_job_card,
    change_status,
    create_job_card,
    overall_status,
    update_job_card,
)


class JobCardCreateView(StaffRequiredMixin, FormView):
    form_class = JobCardForm
    template_name = "jobcards/jobcard_form.html"

    @cached_property
    def vehicle(self):
        return get_object_or_404(
            Vehicle.objects.select_related("customer"),
            pk=self.kwargs["vehicle_pk"],
            is_active=True,
        )

    def form_valid(self, form):
        self.job_card = create_job_card(
            vehicle=self.vehicle,
            services=form.cleaned_data["services"],
            priority=form.cleaned_data["priority"],
            remarks=form.cleaned_data["remarks"],
            odometer_reading=form.cleaned_data["odometer_reading"],
        )

        messages.success(
            self.request,
            f"Job card {self.job_card.job_number} created successfully.",
        )

        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["vehicle"] = self.vehicle
        context["customer"] = self.vehicle.customer
        return context

    def get_success_url(self):
        return reverse("jobcards:detail", kwargs={"pk": self.job_card.pk})


class JobCardEditView(StaffRequiredMixin, FormView):
    form_class = JobCardEditForm
    template_name = "jobcards/jobcard_form.html"

    @cached_property
    def job_card(self):
        return get_object_or_404(
            JobCard.objects.select_related(
                "customer",
                "vehicle",
            ).prefetch_related(
                Prefetch(
                    "services",
                    queryset=JobCardService.objects.filter(
                        is_active=True
                    ).select_related("service"),
                )
            ),
            pk=self.kwargs["pk"],
            is_active=True,
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["job_card"] = self.job_card
        return kwargs

    def form_valid(self, form):
        try:
            update_job_card(
                job_card=self.job_card,
                services=form.cleaned_data["services"],
                priority=form.cleaned_data["priority"],
                remarks=form.cleaned_data["remarks"],
                odometer_reading=form.cleaned_data["odometer_reading"],
            )
        except ValidationError as error:
            form.add_error("services", error)
            return self.form_invalid(form)

        messages.success(
            self.request,
            f"Job card {self.job_card.job_number} updated.",
        )

        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["job_card"] = self.job_card
        context["vehicle"] = self.job_card.vehicle
        context["customer"] = self.job_card.customer
        return context

    def get_success_url(self):
        return reverse("jobcards:detail", kwargs={"pk": self.job_card.pk})


class JobCardDetailView(DetailView):
    model = JobCard
    template_name = "jobcards/jobcard_detail.html"
    context_object_name = "job_card"

    def get_queryset(self):
        queryset = (
            JobCard.objects.filter(is_active=True)
            .select_related("customer", "vehicle")
            .prefetch_related(
                Prefetch(
                    "services",
                    queryset=JobCardService.objects.filter(is_active=True)
                    .select_related("service", "technician")
                    .prefetch_related(
                        Prefetch(
                            "status_logs",
                            queryset=JobCardStatusLog.objects.select_related(
                                "changed_by"
                            ).order_by("-created_at"),
                        )
                    )
                    .order_by("created_at"),
                )
            )
        )

        user = self.request.user

        # A mechanic can only open job cards they have active work on.
        if user.is_mechanic:
            queryset = queryset.filter(
                Exists(
                    JobCardService.objects.filter(
                        job_card=OuterRef("pk"),
                        technician=user,
                        is_active=True,
                    )
                )
            )

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        all_lines = list(self.object.services.all())

        # Mechanics only see the services assigned to them.
        if user.is_mechanic:
            lines = [line for line in all_lines if line.technician_id == user.pk]
        else:
            lines = all_lines

        for line in lines:
            line.status_options = [
                (status.value, status.label)
                for status in allowed_statuses(line, user)
            ]

        all_statuses = [line.status for line in all_lines]
        status = overall_status(all_statuses)

        # Build recent status history across visible lines.
        status_logs = []
        for line in lines:
            for log in line.status_logs.all():
                log.service_name = line.service.name
                status_logs.append(log)
        status_logs.sort(key=lambda item: item.created_at, reverse=True)

        can_cancel = user.can_manage_jobs and any(
            line.status not in (JobStatus.COMPLETED, JobStatus.CANCELLED)
            for line in all_lines
        )

        invoice = None
        notification_form = None
        notification_logs = []
        if user.can_manage_jobs:
            from apps.billing.models import Invoice
            from apps.notifications.forms import SendNotificationForm
            from apps.notifications.models import (
                NotificationChannel,
                NotificationEvent,
                NotificationLog,
            )
            from apps.notifications.services import build_default_message

            invoice = Invoice.objects.filter(
                job_card=self.object, is_active=True
            ).first()
            default_event = (
                NotificationEvent.READY_FOR_PICKUP
                if status == JobCardStatus.COMPLETED
                else NotificationEvent.JOB_CREATED
            )
            default_subject, default_body = build_default_message(
                self.object, default_event
            )
            notification_form = SendNotificationForm(
                initial={
                    "channel": NotificationChannel.WHATSAPP,
                    "event": default_event,
                    "subject": default_subject,
                    "message": default_body,
                }
            )
            notification_logs = list(
                NotificationLog.objects.filter(job_card=self.object)
                .select_related("sent_by")
                .order_by("-created_at")[:5]
            )

        context["lines"] = lines
        context["status_logs"] = status_logs[:20]
        context["overall_status"] = status
        context["overall_status_label"] = JobCardStatus(status).label
        context["can_manage"] = user.can_manage_jobs
        context["can_cancel"] = can_cancel
        context["technicians"] = get_mechanics() if user.can_manage_jobs else []
        context["invoice"] = invoice
        context["notification_form"] = notification_form
        context["notification_logs"] = notification_logs

        return context


class JobCardCancelView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        job_card = get_object_or_404(JobCard, pk=pk, is_active=True)
        note = request.POST.get("note", "")

        try:
            count = cancel_job_card(job_card, request.user, note=note)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            if count:
                messages.success(
                    request,
                    f"Cancelled {count} pending service{'' if count == 1 else 's'} on {job_card.job_number}.",
                )
            else:
                messages.info(
                    request,
                    f"No open services left to cancel on {job_card.job_number}.",
                )

        return redirect("jobcards:detail", pk=job_card.pk)


class JobCardListView(ListView):
    model = JobCard
    template_name = "jobcards/jobcard_list.html"
    context_object_name = "job_cards"
    paginate_by = DEFAULT_PAGE_SIZE

    @cached_property
    def filter_form(self):
        return JobCardFilterForm(self.request.GET)

    def get_queryset(self):
        form = self.filter_form
        form.is_valid()

        data = form.cleaned_data
        range_error = bool(form.non_field_errors())

        return get_job_cards(
            search=data.get("search", ""),
            user=self.request.user,
            status=data.get("status", ""),
            date_from=None if range_error else data.get("date_from"),
            date_to=None if range_error else data.get("date_to"),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        form = self.filter_form
        data = form.cleaned_data

        for job in context["job_cards"]:
            job.job_status_label = JobCardStatus(job.job_status).label

        current_status = data.get("status", "")
        status_label = dict(JobCardStatus.choices).get(current_status, "")

        context["filter_form"] = form
        context["search"] = (data.get("search") or "").strip()
        context["current_status"] = current_status
        context["current_status_label"] = status_label
        context["status_choices"] = JobCardStatus.choices
        context["date_from"] = data.get("date_from")
        context["date_to"] = data.get("date_to")
        context["has_filters"] = bool(
            context["search"]
            or context["current_status"]
            or data.get("date_from")
            or data.get("date_to")
        )

        return context


class MyWorkView(ListView):
    """
    Active services assigned to the signed-in person, most urgent job first,
    with a quick status update on each row.
    """

    template_name = "jobcards/my_work.html"
    context_object_name = "lines"
    paginate_by = DEFAULT_PAGE_SIZE

    TABS = [
        ("", "To Do"),
        (JobStatus.NOT_STARTED.value, "Not Started"),
        (JobStatus.IN_PROGRESS.value, "In Progress"),
        (JobStatus.WAITING_FOR_PARTS.value, "Waiting for Parts"),
        (JobStatus.COMPLETED.value, "Completed"),
        ("ALL", "All"),
    ]

    @property
    def current_status(self):
        value = self.request.GET.get("status", "")
        valid = {tab[0] for tab in self.TABS}
        return value if value in valid else ""

    def get_queryset(self):
        return get_my_work(self.request.user, self.current_status)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        for line in context["lines"]:
            line.status_options = [
                (status.value, status.label)
                for status in allowed_statuses(line, user)
            ]

        counts = get_my_work_counts(user)

        context["tabs"] = [
            (value, label, counts.get(value, 0)) for value, label in self.TABS
        ]
        context["current_status"] = self.current_status
        context["next_url"] = self.request.get_full_path()

        return context


class JobCardPrintView(JobCardDetailView):
    """
    Print-friendly copy of the job card with the same access rules as detail.
    """

    template_name = "jobcards/jobcard_print.html"


class AssignMechanicView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        line = get_object_or_404(
            JobCardService.objects.select_related(
                "job_card",
                "service",
                "technician",
            ),
            pk=pk,
            is_active=True,
            job_card__is_active=True,
        )

        form = AssignMechanicForm(request.POST)

        if form.is_valid():
            technician = form.cleaned_data["technician"]

            try:
                assign_technician(line, technician)
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                if technician:
                    messages.success(
                        request,
                        f"{line.service.name}: assigned to {technician}.",
                    )
                else:
                    messages.success(
                        request,
                        f"{line.service.name}: mechanic removed.",
                    )
        else:
            messages.error(request, "Choose a valid mechanic.")

        return redirect("jobcards:detail", pk=line.job_card_id)


class UpdateStatusView(View):
    http_method_names = ["post"]

    def post(self, request, pk):
        line = get_object_or_404(
            JobCardService.objects.select_related(
                "job_card",
                "service",
                "technician",
            ),
            pk=pk,
            is_active=True,
            job_card__is_active=True,
        )

        user = request.user

        # Mechanics may only update their own services.
        if not user.can_manage_jobs and line.technician_id != user.pk:
            raise PermissionDenied

        form = StatusForm(request.POST)

        if form.is_valid():
            try:
                updated = change_status(
                    line,
                    form.cleaned_data["status"],
                    user,
                    form.cleaned_data["note"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"{line.service.name}: marked {updated.get_status_display()}.",
                )
        else:
            messages.error(request, "Choose a valid status.")

        next_url = request.POST.get("next", "")
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)

        return redirect("jobcards:detail", pk=line.job_card_id)


class JobCardExportView(StaffRequiredMixin, View):
    """Export filtered or ranged (today/week/month) job cards to Excel (.xlsx)."""

    def get(self, request):
        today = timezone.localdate()
        range_key = request.GET.get("range", "")
        form = JobCardFilterForm(request.GET)
        form.is_valid()
        data = form.cleaned_data
        range_error = bool(form.non_field_errors())

        date_from = None if range_error else data.get("date_from")
        date_to = None if range_error else data.get("date_to")
        title = "Job Cards Report"
        tag = "filtered"

        if range_key == "today":
            date_from = date_to = today
            title = "Daily Job Cards Report"
            tag = f"daily_{today.isoformat()}"
        elif range_key == "week":
            date_from = today - timedelta(days=today.weekday())
            date_to = today
            title = "Weekly Job Cards Report"
            tag = f"weekly_{date_from.isoformat()}_to_{date_to.isoformat()}"
        elif range_key == "month":
            date_from = today.replace(day=1)
            date_to = today
            title = "Monthly Job Cards Report"
            tag = f"monthly_{today.strftime('%Y-%m')}"
        elif date_from or date_to:
            tag = f"{date_from.isoformat() if date_from else 'start'}_to_{date_to.isoformat() if date_to else 'now'}"

        queryset = get_job_cards(
            search=data.get("search", ""),
            user=request.user,
            status=data.get("status", ""),
            date_from=date_from,
            date_to=date_to,
        )

        subtitle_parts = []
        if date_from or date_to:
            subtitle_parts.append(
                f"Date: {date_from.strftime('%d %b %Y') if date_from else 'Any'} — "
                f"{date_to.strftime('%d %b %Y') if date_to else 'Any'}"
            )
        if data.get("status"):
            subtitle_parts.append(f"Status: {dict(JobCardStatus.choices).get(data['status'], data['status'])}")
        if data.get("search"):
            subtitle_parts.append(f"Search: {data['search']}")

        buf = build_job_cards_workbook(
            queryset,
            title=title,
            subtitle=" | ".join(subtitle_parts),
        )
        filename = f"job_cards_{tag}.xlsx"
        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class JobCardLiveSnapshotView(StaffRequiredMixin, View):
    """
    Lightweight polling endpoint so Admin / Receptionist views auto-update
    whenever a mechanic updates a service status (e.g., marks Completed).
    """

    def get(self, request):
        job_card_id = (request.GET.get("job_card") or "").strip()

        if job_card_id:
            try:
                job_card = get_object_or_404(JobCard, pk=job_card_id, is_active=True)
            except (ValueError, ValidationError):
                return JsonResponse({"error": "Invalid job card ID."}, status=400)

            lines = list(
                JobCardService.objects.filter(job_card=job_card, is_active=True)
                .order_by("created_at")
                .values("pk", "status", "technician_id", "updated_at")
            )
            statuses = [row["status"] for row in lines]
            overall = overall_status(statuses)
            payload_state = {
                "job_card_id": str(job_card.pk),
                "job_updated": job_card.updated_at.isoformat() if job_card.updated_at else "",
                "overall": overall,
                "lines": [
                    {
                        "id": str(row["pk"]),
                        "status": row["status"],
                        "tech": str(row["technician_id"] or ""),
                        "updated": row["updated_at"].isoformat() if row["updated_at"] else "",
                    }
                    for row in lines
                ],
            }
            signature = hashlib.sha256(
                json.dumps(payload_state, sort_keys=True).encode("utf-8")
            ).hexdigest()[:16]
            return JsonResponse(
                {
                    "signature": signature,
                    "overall_status": overall,
                    "overall_status_label": JobCardStatus(overall).label,
                    "completed_count": statuses.count(JobStatus.COMPLETED),
                    "total_count": len(statuses),
                    "server_time": timezone.localtime().strftime("%H:%M:%S"),
                },
                headers={"Cache-Control": "no-store"},
            )

        jc_stats = JobCard.objects.filter(is_active=True).aggregate(
            total=Count("pk"),
            latest=Max("updated_at"),
        )
        svc_stats = JobCardService.objects.filter(
            is_active=True, job_card__is_active=True
        ).aggregate(
            total=Count("pk"),
            latest=Max("updated_at"),
            not_started=Count("pk", filter=Q(status=JobStatus.NOT_STARTED)),
            in_progress=Count("pk", filter=Q(status=JobStatus.IN_PROGRESS)),
            waiting=Count("pk", filter=Q(status=JobStatus.WAITING_FOR_PARTS)),
            completed=Count("pk", filter=Q(status=JobStatus.COMPLETED)),
            cancelled=Count("pk", filter=Q(status=JobStatus.CANCELLED)),
        )
        payload_state = {
            "jc_total": jc_stats["total"],
            "jc_latest": jc_stats["latest"].isoformat() if jc_stats["latest"] else "",
            "svc_total": svc_stats["total"],
            "svc_latest": svc_stats["latest"].isoformat() if svc_stats["latest"] else "",
            "not_started": svc_stats["not_started"],
            "in_progress": svc_stats["in_progress"],
            "waiting": svc_stats["waiting"],
            "completed": svc_stats["completed"],
            "cancelled": svc_stats["cancelled"],
        }
        signature = hashlib.sha256(
            json.dumps(payload_state, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        return JsonResponse(
            {
                "signature": signature,
                "job_count": jc_stats["total"],
                "service_completed": svc_stats["completed"],
                "service_in_progress": svc_stats["in_progress"],
                "server_time": timezone.localtime().strftime("%H:%M:%S"),
            },
            headers={"Cache-Control": "no-store"},
        )