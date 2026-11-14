from drf_spectacular.utils import extend_schema
from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ledger.models import Transaction
from apps.ledger.api.serializers import TransactionSerializer
from apps.reports.services import aggregates
from apps.reports.services.excel_export import render_statement_xlsx
from apps.reports.services.pdf_statement import render_statement_pdf
from apps.reports.tasks import export_month_excel
from apps.utils.pagination import StandardPagination


class MonthReportView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request):
        year = int(request.query_params["year"])
        month = int(request.query_params["month"])
        kind = request.query_params.get("kind", "expense")
        return Response(aggregates.month_report(user=request.user, year=year, month=month, kind=kind))


class CategoryDrillView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request, category_id: int):
        year = int(request.query_params["year"])
        month = int(request.query_params["month"])
        return Response(
            aggregates.category_drill(user=request.user, category_id=category_id, year=year, month=month)
        )


class SearchView(APIView):
    @extend_schema(responses=TransactionSerializer(many=True))
    def get(self, request):
        q = request.query_params.get("q", "").strip()
        qs = Transaction.objects.filter(user=request.user)
        if q:
            qs = qs.filter(title__icontains=q) | Transaction.objects.filter(user=request.user, note__icontains=q)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs.distinct(), request)
        return paginator.get_paginated_response(TransactionSerializer(page, many=True).data)


class ExportMonthView(APIView):
    """Async Celery export (legacy). Prefer /export/pdf/ and /export/xlsx/ for sync downloads."""

    @extend_schema(responses={202: dict})
    def post(self, request):
        year = int(request.data["year"])
        month = int(request.data["month"])
        async_result = export_month_excel.delay(request.user.id, year, month)
        return Response({"task_id": async_result.id}, status=202)


class ExportPdfView(APIView):
    @extend_schema(responses={200: bytes})
    def get(self, request):
        year = int(request.query_params["year"])
        month = int(request.query_params["month"])
        pdf = render_statement_pdf(user=request.user, year=year, month=month)
        filename = f"ledgermind-statement-{year}-{month:02d}.pdf"
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class ExportXlsxView(APIView):
    @extend_schema(responses={200: bytes})
    def get(self, request):
        year = int(request.query_params["year"])
        month = int(request.query_params["month"])
        data = render_statement_xlsx(user=request.user, year=year, month=month)
        filename = f"ledgermind-statement-{year}-{month:02d}.xlsx"
        response = HttpResponse(
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
