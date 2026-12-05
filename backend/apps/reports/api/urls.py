from django.urls import path

from apps.reports.api.views import (
    CategoryDrillView,
    ExportMonthView,
    ExportPdfView,
    ExportXlsxView,
    MonthReportView,
    RangeReportView,
    SearchView,
)

urlpatterns = [
    path("month/", MonthReportView.as_view(), name="reports-month"),
    path("range/", RangeReportView.as_view(), name="reports-range"),
    path("categories/<int:category_id>/", CategoryDrillView.as_view(), name="reports-category"),
    path("search/", SearchView.as_view(), name="reports-search"),
    path("export/", ExportMonthView.as_view(), name="reports-export"),
    path("export/pdf/", ExportPdfView.as_view(), name="reports-export-pdf"),
    path("export/xlsx/", ExportXlsxView.as_view(), name="reports-export-xlsx"),
]
