from django.urls import path

from .views import (
    ServiceCreateView,
    ServiceListView,
    ServiceToggleActiveView,
    ServiceUpdateView,
)

app_name = "services"

urlpatterns = [
    path("", ServiceListView.as_view(), name="list"),
    path("new/", ServiceCreateView.as_view(), name="create"),
    path("<uuid:pk>/edit/", ServiceUpdateView.as_view(), name="update"),
    path(
        "<uuid:pk>/toggle/",
        ServiceToggleActiveView.as_view(),
        name="toggle_active",
    ),
]