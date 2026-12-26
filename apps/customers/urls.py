from django.urls import path

from .views import (
    CustomerCreateView,
    CustomerDeactivateView,
    CustomerDetailView,
    CustomerListView,
    CustomerUpdateView,
)

app_name = "customers"

urlpatterns = [
    path("", CustomerListView.as_view(), name="list"),
    path("new/", CustomerCreateView.as_view(), name="create"),
    path("<uuid:pk>/", CustomerDetailView.as_view(), name="detail"),
    path("<uuid:pk>/edit/", CustomerUpdateView.as_view(), name="update"),
    path(
        "<uuid:pk>/archive/",
        CustomerDeactivateView.as_view(),
        name="archive",
    ),
]