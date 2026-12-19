from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import DetailView, FormView, ListView

from apps.vehicles.models import Vehicle

from .forms import JobCardForm
from .models import JobCard
from .services import create_job_card
from .selectors import get_job_cards


class JobCardCreateView(FormView):
    form_class = JobCardForm
    template_name = "jobcards/jobcard_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.vehicle = get_object_or_404(
            Vehicle.objects.select_related("customer"),
            pk=kwargs["vehicle_pk"],
            is_active=True,
        )
        return super().dispatch(request, *args, **kwargs)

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


class JobCardDetailView(DetailView):
    model = JobCard
    template_name = "jobcards/jobcard_detail.html"
    context_object_name = "job_card"

    def get_queryset(self):
        return JobCard.objects.select_related(
            "customer",
            "vehicle",
        ).prefetch_related(
            "services__service",
            "services__technician",
        )
        
        
class JobCardListView(ListView):
    model = JobCard
    template_name = "jobcards/jobcard_list.html"
    context_object_name = "job_cards"

    def get_queryset(self):
        return get_job_cards(self.request.GET.get("search", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search"] = self.request.GET.get("search", "").strip()
        return context