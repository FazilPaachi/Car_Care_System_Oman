from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE

from .forms import ServiceForm
from .models import Service


class ServiceListView(StaffRequiredMixin, ListView):
    model = Service
    template_name = "services/service_list.html"
    context_object_name = "services"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        return Service.objects.order_by("-is_active", "name")


class ServiceCreateView(StaffRequiredMixin, CreateView):
    model = Service
    form_class = ServiceForm
    template_name = "services/service_form.html"
    success_url = reverse_lazy("services:list")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f'Service "{self.object.name}" added successfully.',
        )
        return response


class ServiceUpdateView(StaffRequiredMixin, UpdateView):
    model = Service
    form_class = ServiceForm
    template_name = "services/service_form.html"
    success_url = reverse_lazy("services:list")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f'Service "{self.object.name}" updated successfully.',
        )
        return response


class ServiceToggleActiveView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        service = get_object_or_404(Service, pk=pk)
        service.is_active = not service.is_active
        service.save(update_fields=["is_active", "updated_at"])
        state = "activated" if service.is_active else "deactivated"
        messages.success(request, f'Service "{service.name}" {state}.')
        return redirect("services:list")