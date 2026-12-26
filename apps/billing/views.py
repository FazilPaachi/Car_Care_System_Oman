from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import DetailView, FormView, ListView

from apps.accounts.mixins import StaffRequiredMixin
from apps.core.constants import DEFAULT_PAGE_SIZE
from apps.jobcards.choices import JobStatus
from apps.jobcards.models import JobCard

from .forms import InvoiceCreateForm, InvoiceItemForm, RecordPaymentForm
from .models import Invoice, InvoiceItem, PaymentStatus
from .selectors import get_billing_summary, get_invoices
from .services import (
    add_invoice_item,
    create_invoice_for_job_card,
    record_payment,
    remove_invoice_item,
    update_invoice_terms,
    void_invoice,
)


class InvoiceListView(StaffRequiredMixin, ListView):
    model = Invoice
    template_name = "billing/invoice_list.html"
    context_object_name = "invoices"
    paginate_by = DEFAULT_PAGE_SIZE

    def get_queryset(self):
        return get_invoices(
            search=self.request.GET.get("search", ""),
            status=self.request.GET.get("status", ""),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        summary = get_billing_summary()
        context["search"] = self.request.GET.get("search", "").strip()
        context["current_status"] = self.request.GET.get("status", "")
        context["status_choices"] = PaymentStatus.choices
        context["total_collected"] = summary["total_collected"]
        context["total_outstanding"] = summary["total_outstanding"]
        return context


class InvoiceCreateView(StaffRequiredMixin, FormView):
    form_class = InvoiceCreateForm
    template_name = "billing/invoice_create.html"

    @cached_property
    def job_card(self):
        return get_object_or_404(
            JobCard.objects.select_related("customer", "vehicle"),
            pk=self.kwargs["job_card_pk"],
            is_active=True,
        )

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.can_manage_jobs:
            existing = Invoice.objects.filter(
                job_card_id=kwargs["job_card_pk"]
            ).first()
            if existing:
                return redirect("billing:detail", pk=existing.pk)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            self.invoice = create_invoice_for_job_card(
                self.job_card,
                tax_rate=form.cleaned_data["tax_rate"],
                discount_amount=form.cleaned_data["discount_amount"],
                notes=form.cleaned_data["notes"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)

        messages.success(
            self.request,
            f"Invoice {self.invoice.invoice_number} created.",
        )
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lines = (
            self.job_card.services.filter(is_active=True)
            .exclude(status=JobStatus.CANCELLED)
            .select_related("service")
        )
        context["job_card"] = self.job_card
        context["billable_lines"] = lines
        context["estimated_subtotal"] = sum(line.unit_price for line in lines)
        return context

    def get_success_url(self):
        return reverse("billing:detail", kwargs={"pk": self.invoice.pk})


class InvoiceDetailView(StaffRequiredMixin, DetailView):
    model = Invoice
    template_name = "billing/invoice_detail.html"
    context_object_name = "invoice"

    def get_queryset(self):
        return (
            Invoice.objects.filter(is_active=True)
            .select_related("customer", "job_card", "job_card__vehicle")
            .prefetch_related(
                Prefetch(
                    "items",
                    queryset=InvoiceItem.objects.filter(is_active=True).order_by(
                        "created_at"
                    ),
                )
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item_form"] = InvoiceItemForm()
        context["terms_form"] = InvoiceCreateForm(
            initial={
                "tax_rate": self.object.tax_rate,
                "discount_amount": self.object.discount_amount,
                "notes": self.object.notes,
            }
        )
        context["payment_form"] = RecordPaymentForm(
            initial={"amount": self.object.balance_due}
        )
        return context


class InvoicePrintView(InvoiceDetailView):
    template_name = "billing/invoice_print.html"


class InvoiceItemAddView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk, is_active=True)
        form = InvoiceItemForm(request.POST)

        if form.is_valid():
            try:
                add_invoice_item(
                    invoice,
                    item_type=form.cleaned_data["item_type"],
                    description=form.cleaned_data["description"],
                    quantity=form.cleaned_data["quantity"],
                    unit_price=form.cleaned_data["unit_price"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Line item added.")
        else:
            messages.error(request, "Please check the line item details.")

        return redirect("billing:detail", pk=invoice.pk)


class InvoiceItemRemoveView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        item = get_object_or_404(
            InvoiceItem.objects.select_related("invoice"),
            pk=pk,
            is_active=True,
        )
        try:
            remove_invoice_item(item)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Removed '{item.description}'.")

        return redirect("billing:detail", pk=item.invoice_id)


class InvoiceTermsUpdateView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk, is_active=True)
        form = InvoiceCreateForm(request.POST)

        if form.is_valid():
            try:
                update_invoice_terms(
                    invoice,
                    tax_rate=form.cleaned_data["tax_rate"],
                    discount_amount=form.cleaned_data["discount_amount"],
                    notes=form.cleaned_data["notes"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Invoice totals updated.")
        else:
            messages.error(request, "Please enter a valid GST rate and discount.")

        return redirect("billing:detail", pk=invoice.pk)


class InvoicePaymentView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk, is_active=True)
        form = RecordPaymentForm(request.POST)

        if form.is_valid():
            try:
                updated = record_payment(
                    invoice,
                    amount=form.cleaned_data["amount"],
                    payment_method=form.cleaned_data["payment_method"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(
                    request,
                    f"Payment recorded. Status: {updated.get_payment_status_display()}.",
                )
        else:
            messages.error(request, "Enter a valid payment amount and method.")

        return redirect("billing:detail", pk=invoice.pk)


class InvoiceVoidView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk, is_active=True)
        try:
            void_invoice(invoice, note=request.POST.get("note", ""))
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Invoice {invoice.invoice_number} voided.")

        return redirect("billing:detail", pk=invoice.pk)
