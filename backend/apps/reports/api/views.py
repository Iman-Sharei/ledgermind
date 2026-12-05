from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ledger.api.serializers import TransactionSerializer
from apps.ledger.services import queries as ledger_queries
from apps.reports.api.serializers import (
    CategoryDrillSerializer,
    CurrencyMonthQuerySerializer,
    ExportQueuedSerializer,
    ExportRequestSerializer,
    MonthReportSerializer,
    RangeReportQuerySerializer,
    RangeReportSerializer,
    SearchQuerySerializer,
)
from apps.reports.services import aggregates
from apps.reports.services.exports import export_statement
from apps.reports.tasks import export_month_excel
from apps.utils import error_codes
from apps.utils.api.params import MonthReportQuerySerializer, validate_query
from apps.utils.api.schema import errors
from apps.utils.api.throttling import HeavyThrottleMixin
from apps.utils.pagination import StandardPagination


class MonthReportView(APIView):
    @extend_schema(
        summary="Month report for one currency (+ per-currency totals), optionally one account",
        parameters=[MonthReportQuerySerializer],
        responses={200: MonthReportSerializer, **errors(400, 401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def get(self, request):
        params = validate_query(MonthReportQuerySerializer, request)
        return Response(aggregates.month_report(user=request.user, **params))


class RangeReportView(APIView):
    @extend_schema(
        summary="Report for any date range (≤ 366 days), optionally one account",
        parameters=[RangeReportQuerySerializer],
        responses={
            200: RangeReportSerializer,
            **errors(400, 401, 404, s400=error_codes.REPORT_RANGE_INVALID, s404=error_codes.ACCOUNT_NOT_FOUND),
        },
    )
    def get(self, request):
        params = validate_query(RangeReportQuerySerializer, request)
        return Response(aggregates.period_report(user=request.user, **params))


class CategoryDrillView(APIView):
    @extend_schema(
        summary="A category (and its children) in a month: transactions, per-day groups, last 3 months",
        parameters=[CurrencyMonthQuerySerializer],
        responses={
            200: CategoryDrillSerializer,
            **errors(400, 401, 404, s404=f"{error_codes.CATEGORY_NOT_FOUND} | {error_codes.ACCOUNT_NOT_FOUND}"),
        },
    )
    def get(self, request, category_id: int):
        params = validate_query(CurrencyMonthQuerySerializer, request)
        return Response(aggregates.category_drill(user=request.user, category_id=category_id, **params))


class SearchView(APIView):
    @extend_schema(
        summary="Search transactions by title, note, category or party",
        parameters=[SearchQuerySerializer],
        responses={200: TransactionSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(SearchQuerySerializer, request)
        qs = ledger_queries.filter_transactions(user=request.user, filters=params)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(TransactionSerializer(page, many=True).data)


class ExportMonthView(HeavyThrottleMixin, APIView):
    """Async Celery export (legacy). Prefer /export/pdf/ and /export/xlsx/ for sync downloads."""

    @extend_schema(
        summary="Queue an XLSX statement export",
        request=ExportRequestSerializer,
        responses={202: ExportQueuedSerializer, **errors(400, 401, 429)},
    )
    def post(self, request):
        ser = ExportRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        async_result = export_month_excel.delay(request.user.id, data["year"], data["month"], data.get("currency"), data.get("account_id"))
        return Response({"task_id": async_result.id}, status=202)


def _download(request, fmt: str) -> HttpResponse:
    params = validate_query(ExportRequestSerializer, request)
    payload, content_type, filename = export_statement(user=request.user, fmt=fmt, **params)
    response = HttpResponse(payload, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


class ExportPdfView(HeavyThrottleMixin, APIView):
    @extend_schema(
        summary="Download a monthly PDF statement",
        parameters=[ExportRequestSerializer],
        responses={200: OpenApiResponse(OpenApiTypes.BINARY, description="application/pdf"), **errors(400, 401, 429)},
    )
    def get(self, request):
        return _download(request, "pdf")


class ExportXlsxView(HeavyThrottleMixin, APIView):
    @extend_schema(
        summary="Download a monthly XLSX statement",
        parameters=[ExportRequestSerializer],
        responses={200: OpenApiResponse(OpenApiTypes.BINARY, description="xlsx"), **errors(400, 401, 429)},
    )
    def get(self, request):
        return _download(request, "xlsx")
