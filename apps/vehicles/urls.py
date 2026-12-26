from django.urls import path

from .views import (
    VehicleCreateView,
    VehicleDeactivateView,
    VehicleDetailView,
    VehicleListView,
    VehicleUpdateView,
)

app_name = "vehicles"

urlpatterns = [
    path("", VehicleListView.as_view(), name="list"),
    path("<uuid:pk>/", VehicleDetailView.as_view(), name="detail"),
    path("<uuid:pk>/edit/", VehicleUpdateView.as_view(), name="update"),
    path("<uuid:pk>/archive/", VehicleDeactivateView.as_view(), name="archive"),
    path(
        "customer/<uuid:customer_pk>/new/",
        VehicleCreateView.as_view(),
        name="create",
    ),
]