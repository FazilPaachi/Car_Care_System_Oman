from django.urls import path

from .views import VehicleCreateView, VehicleDetailView, VehicleListView

app_name = "vehicles"

urlpatterns = [
    path("", VehicleListView.as_view(), name="list"),
    path("<uuid:pk>/", VehicleDetailView.as_view(), name="detail"),
    path(
        "customer/<uuid:customer_pk>/new/",
        VehicleCreateView.as_view(),
        name="create",
    ),
]