from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.customers.models import Customer
from apps.jobcards.choices import JobStatus
from apps.jobcards.models import JobCard, JobCardService

from .forms import VehicleForm
from .models import Vehicle
from .selectors import get_vehicles


class VehicleCreateView(StaffRequiredMixin, CreateView):
    model = Vehicle
    form_class = VehicleForm
    template_name = "vehicles/vehicle_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.customer = get_object_or_404(
            Customer,
            pk=kwargs["customer_pk"],
            is_active=True,
        )
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.customer = self.customer
        response = super().form_valid(form)
        messages.success(self.request, "Vehicle added successfully.")
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["customer"] = self.customer
        return context

    def get_success_url(self):
        return reverse("vehicles:detail", kwargs={"pk": self.object.pk})


class VehicleUpdateView(StaffRequiredMixin, UpdateView):
    model = Vehicle
    form_class = VehicleForm
    template_name = "vehicles/vehicle_form.html"

    def get_queryset(self):
        return Vehicle.objects.filter(is_active=True).select_related("customer")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Vehicle {self.object.registration_number} updated.",
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["customer"] = self.object.customer
        return context

    def get_success_url(self):
        return reverse("vehicles:detail", kwargs={"pk": self.object.pk})


class VehicleDeactivateView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        vehicle = get_object_or_404(
            Vehicle.objects.select_related("customer"),
            pk=pk,
            is_active=True,
        )

        has_open_work = JobCardService.objects.filter(
            job_card__vehicle=vehicle,
            job_card__is_active=True,
            is_active=True,
            status__in=[
                JobStatus.NOT_ASSIGNED,
                JobStatus.NOT_STARTED,
                JobStatus.IN_PROGRESS,
                JobStatus.WAITING_FOR_PARTS,
            ],
        ).exists()

        if has_open_work:
            messages.error(
                request,
                "This vehicle still has open job cards. Complete or cancel them before archiving.",
            )
            return redirect("vehicles:detail", pk=vehicle.pk)

        vehicle.is_active = False
        vehicle.save(update_fields=["is_active", "updated_at"])
        messages.success(
            request,
            f"Vehicle {vehicle.registration_number} archived.",
        )
        return redirect("customers:detail", pk=vehicle.customer_id)


class VehicleDetailView(StaffRequiredMixin, DetailView):
    model = Vehicle
    template_name = "vehicles/vehicle_detail.html"
    context_object_name = "vehicle"

    def get_queryset(self):
        return (
            Vehicle.objects.filter(is_active=True)
            .select_related("customer")
            .prefetch_related(
                Prefetch(
                    "job_cards",
                    queryset=JobCard.objects.filter(is_active=True).order_by(
                        "-created_at"
                    ),
                )
            )
        )


class VehicleListView(StaffRequiredMixin, ListView):
    model = Vehicle
    template_name = "vehicles/vehicle_list.html"
    context_object_name = "vehicles"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        return get_vehicles(self.request.GET.get("search", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search"] = self.request.GET.get("search", "").strip()
        return context