from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.agent_ui.api.serializers import (
    AgentAdviseInputSerializer,
    AgentAskInputSerializer,
    AgentBudgetPlanInputSerializer,
    AgentBudgetRulesOutputSerializer,
    AgentBudgetRulesQuerySerializer,
    AgentCaptureInputSerializer,
    AgentCategorizeInputSerializer,
    AgentLocaleQuerySerializer,
    AgentStripOutputSerializer,
    AgentSuggestionOutputSerializer,
    CategorySuggestionSerializer,
)
from apps.agent_ui.services import advisor as advisor_services
from apps.agent_ui.services.guardrails import assert_agent_enabled
from apps.agent_ui.services.insights import refresh_insights
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_AGENT_ERRORS = errors(
    400, 401, 429, 503, s429=f"{error_codes.AGENT_RATE_LIMITED} or {error_codes.AGENT_BUSY}", s503=error_codes.AGENT_DISABLED
)


class AgentStripView(APIView):
    @extend_schema(
        summary="Home agent strip (top insight or cached advice; never fails)",
        parameters=[AgentLocaleQuerySerializer],
        responses={200: AgentStripOutputSerializer, **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(AgentLocaleQuerySerializer, request)
        return Response(advisor_services.strip_suggestion(user=request.user, locale=params.get("locale")))


class AgentAskView(APIView):
    @extend_schema(
        summary="Ask LedgerMind: record what you describe, check affordability, plan budgets or answer questions",
        request=AgentAskInputSerializer,
        responses={200: AgentSuggestionOutputSerializer, **_AGENT_ERRORS},
    )
    def post(self, request):
        ser = AgentAskInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = advisor_services.ask(user=request.user, **ser.validated_data)
        return Response(advisor_services.suggestion_payload(obj))


class AgentAdviseView(APIView):
    @extend_schema(
        summary="Ask the agent (affordability, loans, installments, spending)",
        request=AgentAdviseInputSerializer,
        responses={200: AgentSuggestionOutputSerializer, **_AGENT_ERRORS},
    )
    def post(self, request):
        ser = AgentAdviseInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = advisor_services.advise(user=request.user, **ser.validated_data)
        return Response(advisor_services.suggestion_payload(obj))


class AgentCaptureView(APIView):
    @extend_schema(
        summary="Turn typed text into a draft transaction (recorded only when you confirm)",
        request=AgentCaptureInputSerializer,
        responses={200: AgentSuggestionOutputSerializer, **_AGENT_ERRORS},
    )
    def post(self, request):
        ser = AgentCaptureInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = advisor_services.capture_transaction(user=request.user, **ser.validated_data)
        return Response(advisor_services.suggestion_payload(obj))


class AgentCategorizeView(APIView):
    @extend_schema(
        summary="Suggest categories for a transaction title",
        request=AgentCategorizeInputSerializer,
        responses={200: CategorySuggestionSerializer(many=True), **_AGENT_ERRORS},
    )
    def post(self, request):
        ser = AgentCategorizeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        return Response(
            advisor_services.categorize(
                user=request.user, title=data["title"], txn_type=data["type"], limit=data["limit"], use_llm=data["use_llm"]
            )
        )


class AgentBudgetPlanView(APIView):
    @extend_schema(
        summary="Propose monthly budget limits from recent spending (confirm to apply)",
        request=AgentBudgetPlanInputSerializer,
        responses={200: AgentSuggestionOutputSerializer, **_AGENT_ERRORS},
    )
    def post(self, request):
        ser = AgentBudgetPlanInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = advisor_services.budget_plan_suggestion(user=request.user, **ser.validated_data)
        return Response(advisor_services.suggestion_payload(obj))


class AgentInsightsView(APIView):
    @extend_schema(
        summary="Refresh and list proactive insights (budget pace, cash shortfall, due dues…)",
        parameters=[AgentLocaleQuerySerializer],
        responses={200: AgentSuggestionOutputSerializer(many=True), **errors(400, 401, 503, s503=error_codes.AGENT_DISABLED)},
    )
    def get(self, request):
        assert_agent_enabled()
        params = validate_query(AgentLocaleQuerySerializer, request)
        insights = refresh_insights(user=request.user, locale=params.get("locale"))
        return Response([advisor_services.suggestion_payload(s) for s in insights])


class AgentBudgetRulesView(APIView):
    @extend_schema(
        summary="Explain how my budgets work this month (rules + progress), in my language",
        parameters=[AgentBudgetRulesQuerySerializer],
        responses={200: AgentBudgetRulesOutputSerializer, **errors(400, 401, 503, s503=error_codes.AGENT_DISABLED)},
    )
    def get(self, request):
        assert_agent_enabled()
        params = validate_query(AgentBudgetRulesQuerySerializer, request)
        return Response(advisor_services.budget_rules_payload(user=request.user, **params))
