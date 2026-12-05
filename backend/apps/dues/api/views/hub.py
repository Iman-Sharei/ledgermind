from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    DayAgendaQuerySerializer,
    DayAgendaSerializer,
    DebtSerializer,
    DueHubSerializer,
    LinkCashSerializer,
    MonthCalendarSerializer,
)
from apps.dues.services import agenda as agenda_services
from apps.dues.services import debts as debt_services
from apps.dues.services.hub import hub_summary
from apps.utils import error_codes
from apps.utils.api.params import YearMonthQuerySerializer, validate_query
from apps.utils.api.schema import errors
from apps.utils.exceptions import BusinessRuleViolationError


class DueHubView(APIView):
    @extend_schema(summary="Dues hub tiles + what is due soon", responses={200: DueHubSerializer, **errors(401)})
    def get(self, request):
        return Response(hub_summary(user=request.user))


class DayAgendaView(APIView):
    @extend_schema(
        summary="One day: its transactions (optionally one account), notes and what is due",
        parameters=[DayAgendaQuerySerializer],
        responses={200: DayAgendaSerializer, **errors(400, 401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def get(self, request):
        params = validate_query(DayAgendaQuerySerializer, request)
        agenda = agenda_services.day_agenda(user=request.user, day=params["date"], account_id=params.get("account_id"))
        return Response(DayAgendaSerializer(agenda).data)


class MonthCalendarView(APIView):
    @extend_schema(
        summary="Calendar marks: which days of a month have transactions, notes or dues",
        parameters=[YearMonthQuerySerializer],
        responses={200: MonthCalendarSerializer, **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(YearMonthQuerySerializer, request)
        return Response(MonthCalendarSerializer(agenda_services.month_calendar(user=request.user, **params)).data)


class DebtListCreateView(APIView):
    """Legacy read-only list. Create is deprecated — use Party ledger."""

    @extend_schema(summary="List legacy debts (read-only)", responses={200: DebtSerializer(many=True), **errors(401)})
    def get(self, request):
        return Response(DebtSerializer(debt_services.list_debts(user=request.user), many=True).data)

    @extend_schema(
        summary="Deprecated: create debts via the party ledger",
        request=None,
        responses=errors(400, 401, s400=error_codes.USE_PARTY_LEDGER),
    )
    def post(self, request):
        raise BusinessRuleViolationError(
            detail="Use /api/dues/parties/ pay/receive instead of legacy debts.",
            code=error_codes.USE_PARTY_LEDGER,
        )


class DebtLinkCashView(APIView):
    """Legacy — prefer Party pay/receive."""

    @extend_schema(
        summary="Deprecated: settle debts via party pay/receive",
        request=LinkCashSerializer,
        responses=errors(400, 401, s400=error_codes.USE_PARTY_LEDGER),
    )
    def post(self, request, debt_id: int):
        raise BusinessRuleViolationError(
            detail="Use /api/dues/parties/{id}/pay|receive/ instead.",
            code=error_codes.USE_PARTY_LEDGER,
        )
