from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.vehicles.models import Vehicle

from .forms import CustomerForm
from .models import Customer
from .selectors import get_customers
from .services import deactivate_customer


class CustomerListView(StaffRequiredMixin, ListView):
    model = Customer
    template_name = "customers/customer_list.html"
    context_object_name = "customers"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        return get_customers(self.request.GET.get("search", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search"] = self.request.GET.get("search", "").strip()
        return context


class CustomerCreateView(StaffRequiredMixin, CreateView):
    model = Customer
    form_class = CustomerForm
    template_name = "customers/customer_form.html"

    def get_success_url(self):
        return reverse("customers:detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f'Customer "{self.object.full_name}" created successfully.',
        )
        return response


class CustomerUpdateView(StaffRequiredMixin, UpdateView):
    model = Customer
    form_class = CustomerForm
    template_name = "customers/customer_form.html"

    def get_queryset(self):
        return Customer.objects.filter(is_active=True)

    def get_success_url(self):
        return reverse("customers:detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f'Customer "{self.object.full_name}" updated successfully.',
        )
        return response


class CustomerDeactivateView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        customer = get_object_or_404(Customer, pk=pk, is_active=True)
        try:
            deactivate_customer(customer)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return redirect("customers:detail", pk=customer.pk)

        messages.success(
            request,
            f'Customer "{customer.full_name}" archived successfully.',
        )
        return redirect("customers:list")


class CustomerDetailView(StaffRequiredMixin, DetailView):
    model = Customer
    template_name = "customers/customer_detail.html"
    context_object_name = "customer"

    def get_queryset(self):
        return Customer.objects.filter(is_active=True).prefetch_related(
            Prefetch(
                "vehicles",
                queryset=Vehicle.objects.filter(is_active=True),
            )
        )