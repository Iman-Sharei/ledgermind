from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    ReminderCreateSerializer,
    ReminderGenerateResultSerializer,
    ReminderListQuerySerializer,
    ReminderSerializer,
    ReminderUpdateSerializer,
)
from apps.dues.services import reminders as reminder_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_REMINDER_404 = {"s404": error_codes.REMINDER_NOT_FOUND}


class ReminderListCreateView(APIView):
    @extend_schema(
        summary="List reminders",
        parameters=[ReminderListQuerySerializer],
        responses={200: ReminderSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(ReminderListQuerySerializer, request)
        qs = reminder_services.list_reminders(user=request.user, is_done=params.get("is_done"))
        return Response(ReminderSerializer(qs, many=True).data)

    @extend_schema(
        summary="Create a reminder",
        request=ReminderCreateSerializer,
        responses={201: ReminderSerializer, **errors(400, 401, s400=error_codes.REMINDER_TITLE_REQUIRED)},
    )
    def post(self, request):
        ser = ReminderCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        reminder = reminder_services.create_reminder(user=request.user, **ser.validated_data)
        return Response(ReminderSerializer(reminder).data, status=201)


class ReminderDetailView(APIView):
    @extend_schema(
        summary="Edit or complete a reminder",
        request=ReminderUpdateSerializer,
        responses={200: ReminderSerializer, **errors(400, 401, 404, **_REMINDER_404)},
    )
    def patch(self, request, reminder_id: int):
        ser = ReminderUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        reminder = reminder_services.update_reminder(user=request.user, reminder_id=reminder_id, **ser.validated_data)
        return Response(ReminderSerializer(reminder).data)

    @extend_schema(summary="Delete a reminder", request=None, responses={204: None, **errors(401, 404, **_REMINDER_404)})
    def delete(self, request, reminder_id: int):
        reminder_services.delete_reminder(user=request.user, reminder_id=reminder_id)
        return Response(status=204)


class ReminderGenerateView(APIView):
    @extend_schema(
        summary="Generate due reminders now (installments, cheques, notes, daily nudge)",
        request=None,
        responses={200: ReminderGenerateResultSerializer, **errors(401)},
    )
    def post(self, request):
        return Response({"created": reminder_services.generate_due_reminders(user=request.user)})
