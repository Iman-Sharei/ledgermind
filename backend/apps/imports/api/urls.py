from django.urls import path

from apps.imports.api.views import CsvImportView

urlpatterns = [
    path("csv/", CsvImportView.as_view(), name="imports-csv"),
]
