from django.contrib import messages
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView

from .forms import ServiceForm
from .models import Service


class ServiceListView(ListView):
    model = Service
    template_name = "services/service_list.html"
    context_object_name = "services"


class ServiceCreateView(CreateView):
    model = Service
    form_class = ServiceForm
    template_name = "services/service_form.html"
    success_url = reverse_lazy("services:list")

    def form_valid(self, form):
        response = super().form_valid(form)

        messages.success(
            self.request,
            f'Service "{self.object.name}" added successfully.'
        )

        return response