from django.urls import path

from .views import (
    AssignMechanicView,
    JobCardCancelView,
    JobCardCreateView,
    JobCardDetailView,
    JobCardEditView,
    JobCardExportView,
    JobCardListView,
    JobCardLiveSnapshotView,
    JobCardPrintView,
    MyWorkView,
    UpdateStatusView,
)

app_name = "jobcards"

urlpatterns = [
    path("", JobCardListView.as_view(), name="list"),
    path("export.xlsx", JobCardExportView.as_view(), name="export_xlsx"),
    path("live-status/", JobCardLiveSnapshotView.as_view(), name="live_snapshot"),
    path("my-work/", MyWorkView.as_view(), name="my_work"),
    path("<uuid:pk>/", JobCardDetailView.as_view(), name="detail"),
    path("<uuid:pk>/edit/", JobCardEditView.as_view(), name="edit"),
    path("<uuid:pk>/cancel/", JobCardCancelView.as_view(), name="cancel"),
    path("<uuid:pk>/print/", JobCardPrintView.as_view(), name="print"),
    path(
        "vehicle/<uuid:vehicle_pk>/new/",
        JobCardCreateView.as_view(),
        name="create",
    ),
    path(
        "service/<uuid:pk>/assign/",
        AssignMechanicView.as_view(),
        name="assign",
    ),
    path(
        "service/<uuid:pk>/status/",
        UpdateStatusView.as_view(),
        name="update_status",
    ),
]