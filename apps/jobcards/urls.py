from django.urls import path

from .views import JobCardCreateView, JobCardDetailView, JobCardListView

app_name = "jobcards"

urlpatterns = [
    path("", JobCardListView.as_view(), name="list"),
    path("<uuid:pk>/", JobCardDetailView.as_view(), name="detail"),
    path(
        "vehicle/<uuid:vehicle_pk>/new/",
        JobCardCreateView.as_view(),
        name="create",
    ),
]