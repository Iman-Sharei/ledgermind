from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.budget.api.serializers import BudgetRowSerializer, BudgetUpsertSerializer
from apps.budget.services import budget as budget_services
from apps.utils import error_codes
from apps.utils.api.params import YearMonthQuerySerializer, validate_query
from apps.utils.api.schema import errors


class BudgetMonthView(APIView):
    @extend_schema(
        summary="Budget limits vs spend for a month (defaults to the current month)",
        parameters=[YearMonthQuerySerializer],
        responses={200: BudgetRowSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(YearMonthQuerySerializer, request)
        return Response(budget_services.month_budget_progress(user=request.user, **params))

    @extend_schema(
        summary="Create or update a monthly limit for an expense category",
        request=BudgetUpsertSerializer,
        responses={
            201: BudgetRowSerializer,
            **errors(400, 401, 404, s400=error_codes.BUDGET_CATEGORY_NOT_EXPENSE, s404=error_codes.CATEGORY_NOT_FOUND),
        },
    )
    def post(self, request):
        ser = BudgetUpsertSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = budget_services.upsert_budget(user=request.user, **ser.validated_data)
        rows = budget_services.month_budget_progress(user=request.user, year=obj.year, month=obj.month)
        row = next(r for r in rows if r["id"] == obj.id)
        return Response(row, status=201)


class BudgetDetailView(APIView):
    @extend_schema(
        summary="Delete a budget limit",
        request=None,
        responses={204: None, **errors(401, 404, s404=error_codes.BUDGET_NOT_FOUND)},
    )
    def delete(self, request, budget_id: int):
        budget_services.delete_budget(user=request.user, budget_id=budget_id)
        return Response(status=204)
