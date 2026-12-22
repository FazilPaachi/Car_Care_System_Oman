from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, OuterRef, Prefetch
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import DetailView, FormView, ListView
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts.mixins import StaffRequiredMixin
from apps.vehicles.models import Vehicle

from .forms import (
    AssignMechanicForm,
    JobCardEditForm,
    JobCardFilterForm,
    JobCardForm,
    StatusForm,
)

from .choices import JobCardStatus, JobStatus
from .models import JobCard, JobCardService
from .selectors import (
    get_job_cards,
    get_mechanics,
    get_my_work,
    get_my_work_counts,
)

from .services import (
    allowed_statuses,
    assign_technician,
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
            ).prefetch_related("services__service"),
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
                    queryset=JobCardService.objects.select_related(
                        "service",
                        "technician",
                    ).order_by("created_at"),
                )
            )
        )

        user = self.request.user

        # A mechanic can only open job cards they have work on.
        if user.is_mechanic:
            queryset = queryset.filter(
                Exists(
                    JobCardService.objects.filter(
                        job_card=OuterRef("pk"),
                        technician=user,
                    )
                )
            )

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        lines = list(self.object.services.all())

        # Mechanics only see the services assigned to them.
        if user.is_mechanic:
            lines = [line for line in lines if line.technician_id == user.pk]

        # What each person may change this service to. The template shows the
        # update form only when this list is not empty.
        for line in lines:
            line.status_options = [
                (status.value, status.label)
                for status in allowed_statuses(line, user)
            ]

        # Overall status is based on the whole job card, even when a mechanic
        # only sees their own lines.
        all_statuses = [line.status for line in self.object.services.all()]
        status = overall_status(all_statuses)

        context["lines"] = lines
        context["overall_status"] = status
        context["overall_status_label"] = JobCardStatus(status).label
        context["can_manage"] = user.can_manage_jobs
        context["technicians"] = get_mechanics() if user.can_manage_jobs else []

        return context

class JobCardListView(ListView):
    model = JobCard
    template_name = "jobcards/jobcard_list.html"
    context_object_name = "job_cards"

    @cached_property
    def filter_form(self):
        return JobCardFilterForm(self.request.GET)

    def get_queryset(self):
        form = self.filter_form
        form.is_valid()

        # cleaned_data holds the fields that passed validation. If the date
        # range is back to front (error on the whole form), ignore both dates.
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

        context["filter_form"] = form
        context["search"] = (data.get("search") or "").strip()
        context["current_status"] = data.get("status", "")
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
    The services assigned to the signed-in person, one row per service, most
    urgent job first, with a quick status update on each row.
    """

    template_name = "jobcards/my_work.html"
    context_object_name = "lines"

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
    A print-friendly copy of the job card. Uses the same access rules as the
    detail page: mechanics can only print job cards they have work on, and
    only see their own services.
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
            job_card__is_active=True,
        )

        user = request.user

        # Mechanics may only update their own services.
        if not user.can_manage_jobs and line.technician_id != user.pk:
            raise PermissionDenied

        form = StatusForm(request.POST)

        if form.is_valid():
            try:
                change_status(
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
                    f"{line.service.name}: marked {line.get_status_display()}.",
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