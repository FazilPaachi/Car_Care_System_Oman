from django.urls import path

from .views import (
    DailyClosingExportView,
    DailyClosingHistoryView,
    DailyClosingPrintView,
    DailyClosingReopenView,
    DailyClosingView,
    ExpenseDeleteView,
    ExpenseListCreateView,
    PeriodReportExportView,
    PeriodReportView,
    QuickSalePresetDeleteView,
    QuickSalePresetEditView,
    QuickSalePresetListView,
    QuickSalePresetToggleView,
    QuickSaleView,
)

app_name = "dailyclosing"

urlpatterns = [
    path("", DailyClosingView.as_view(), name="closing"),
    path("history/", DailyClosingHistoryView.as_view(), name="history"),
    path("quick-sale/", QuickSaleView.as_view(), name="quick_sale"),
    path("expenses/", ExpenseListCreateView.as_view(), name="expenses"),
    path("expenses/<uuid:pk>/delete/", ExpenseDeleteView.as_view(), name="expense_delete"),
    path("reports/", PeriodReportView.as_view(), name="reports"),
    path("reports/export.xlsx", PeriodReportExportView.as_view(), name="reports_export_xlsx"),
    path("presets/", QuickSalePresetListView.as_view(), name="presets"),
    path("presets/<uuid:pk>/edit/", QuickSalePresetEditView.as_view(), name="preset_edit"),
    path("presets/<uuid:pk>/toggle/", QuickSalePresetToggleView.as_view(), name="preset_toggle"),
    path("presets/<uuid:pk>/delete/", QuickSalePresetDeleteView.as_view(), name="preset_delete"),
    path("<uuid:pk>/reopen/", DailyClosingReopenView.as_view(), name="reopen"),
    path("<str:target_date>/export.xlsx", DailyClosingExportView.as_view(), name="export_xlsx"),
    path("<str:target_date>/print/", DailyClosingPrintView.as_view(), name="print"),
]
