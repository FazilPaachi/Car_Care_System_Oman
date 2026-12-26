from django.urls import path

from .views import (
    InvoiceCreateView,
    InvoiceDetailView,
    InvoiceItemAddView,
    InvoiceItemRemoveView,
    InvoiceListView,
    InvoicePaymentView,
    InvoicePrintView,
    InvoiceTermsUpdateView,
    InvoiceVoidView,
    PaymentReverseView,
)

app_name = "billing"

urlpatterns = [
    path("", InvoiceListView.as_view(), name="list"),
    path(
        "jobcard/<uuid:job_card_pk>/new/",
        InvoiceCreateView.as_view(),
        name="create",
    ),
    path("<uuid:pk>/", InvoiceDetailView.as_view(), name="detail"),
    path("<uuid:pk>/print/", InvoicePrintView.as_view(), name="print"),
    path("<uuid:pk>/items/add/", InvoiceItemAddView.as_view(), name="item_add"),
    path(
        "items/<uuid:pk>/remove/",
        InvoiceItemRemoveView.as_view(),
        name="item_remove",
    ),
    path("<uuid:pk>/terms/", InvoiceTermsUpdateView.as_view(), name="update_terms"),
    path("<uuid:pk>/payment/", InvoicePaymentView.as_view(), name="payment"),
    path(
        "payments/<uuid:pk>/reverse/",
        PaymentReverseView.as_view(),
        name="payment_reverse",
    ),
    path("<uuid:pk>/void/", InvoiceVoidView.as_view(), name="void"),
]
