from django.urls import path

from .views import (
    StockAdjustView,
    StockCreateView,
    StockDeleteView,
    StockDetailView,
    StockExportView,
    StockListView,
    StockUpdateView,
)

app_name = "inventory"

urlpatterns = [
    path("", StockListView.as_view(), name="list"),
    path("new/", StockCreateView.as_view(), name="create"),
    path("export.xlsx", StockExportView.as_view(), name="export_xlsx"),
    path("<uuid:pk>/", StockDetailView.as_view(), name="detail"),
    path("<uuid:pk>/edit/", StockUpdateView.as_view(), name="update"),
    path("<uuid:pk>/adjust/", StockAdjustView.as_view(), name="adjust"),
    path("<uuid:pk>/delete/", StockDeleteView.as_view(), name="delete"),
]
