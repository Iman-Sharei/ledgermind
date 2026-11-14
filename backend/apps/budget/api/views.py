from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.budget.api.serializers import BudgetUpsertSerializer
from apps.budget.services import budget as budget_services


class BudgetMonthView(APIView):
    @extend_schema(responses={200: list})
    def get(self, request):
        year = int(request.query_params.get("year"))
        month = int(request.query_params.get("month"))
        return Response(budget_services.month_budget_progress(user=request.user, year=year, month=month))

    @extend_schema(request=BudgetUpsertSerializer, responses={201: dict})
    def post(self, request):
        ser = BudgetUpsertSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = budget_services.upsert_budget(user=request.user, **data)
        return Response({"id": obj.id}, status=201)
