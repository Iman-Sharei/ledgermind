from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.agent_ui.api.serializers import (
    AgentConfirmInputSerializer,
    AgentConfirmOutputSerializer,
    AgentFeedbackInputSerializer,
    AgentFeedbackOutputSerializer,
    AgentSuggestionListQuerySerializer,
    AgentSuggestionOutputSerializer,
)
from apps.agent_ui.services import advisor as advisor_services
from apps.agent_ui.services import confirm as confirm_services
from apps.agent_ui.services import undo as undo_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors
from apps.utils.pagination import StandardPagination

_NOT_FOUND = {"s404": error_codes.AGENT_SUGGESTION_NOT_FOUND}


class AgentSuggestionListView(APIView):
    @extend_schema(
        summary="Suggestion history",
        parameters=[AgentSuggestionListQuerySerializer],
        responses={200: AgentSuggestionOutputSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(AgentSuggestionListQuerySerializer, request)
        qs = advisor_services.list_suggestions(user=request.user, **params)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([advisor_services.suggestion_payload(s) for s in page])


class AgentSuggestionDetailView(APIView):
    @extend_schema(
        summary="Get one suggestion",
        responses={200: AgentSuggestionOutputSerializer, **errors(401, 404, **_NOT_FOUND)},
    )
    def get(self, request, suggestion_id: int):
        obj = advisor_services.get_suggestion(user=request.user, suggestion_id=suggestion_id)
        return Response(advisor_services.suggestion_payload(obj))


class AgentSuggestionConfirmView(APIView):
    @extend_schema(
        summary="Confirm and apply proposed agent actions (atomic)",
        request=AgentConfirmInputSerializer,
        responses={
            200: AgentConfirmOutputSerializer,
            **errors(
                400, 401, 404, 409,
                s400=f"{error_codes.AGENT_INVALID_ACTION} | {error_codes.AGENT_ALTERNATIVE_ACTIONS}",
                s409=error_codes.AGENT_SUGGESTION_NOT_CONFIRMABLE,
                **_NOT_FOUND,
            ),
        },
    )
    def post(self, request, suggestion_id: int):
        ser = AgentConfirmInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        result = confirm_services.confirm_suggestion(
            user=request.user,
            suggestion_id=suggestion_id,
            action_types=data.get("action_types"),
            action_indexes=data.get("action_indexes"),
            overrides=data.get("overrides"),
        )
        return Response(result)


class AgentSuggestionUndoView(APIView):
    @extend_schema(
        summary="Undo a confirmed agent suggestion (compensating actions, atomic)",
        request=None,
        responses={
            200: AgentConfirmOutputSerializer,
            **errors(
                401, 404, 409,
                s409=f"{error_codes.AGENT_UNDO_UNAVAILABLE} | {error_codes.AGENT_UNDO_CONFLICT}",
                **_NOT_FOUND,
            ),
        },
    )
    def post(self, request, suggestion_id: int):
        return Response(undo_services.undo_suggestion(user=request.user, suggestion_id=suggestion_id))


class AgentSuggestionFeedbackView(APIView):
    @extend_schema(
        summary="Accept or dismiss an agent suggestion",
        request=AgentFeedbackInputSerializer,
        responses={200: AgentFeedbackOutputSerializer, **errors(400, 401, 404, 409, **_NOT_FOUND)},
    )
    def post(self, request, suggestion_id: int):
        ser = AgentFeedbackInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = confirm_services.feedback_suggestion(
            user=request.user,
            suggestion_id=suggestion_id,
            action=ser.validated_data["action"],
            note=ser.validated_data.get("note") or "",
        )
        return Response(result)
