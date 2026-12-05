from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import NoteCreateSerializer, NoteListQuerySerializer, NoteSerializer, NoteUpdateSerializer
from apps.dues.services import notes as note_services
from apps.utils import error_codes
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors

_NOTE_404 = {"s404": error_codes.NOTE_NOT_FOUND}


class NoteListCreateView(APIView):
    @extend_schema(
        summary="List notes (optional search)", parameters=[NoteListQuerySerializer], responses={200: NoteSerializer(many=True), **errors(400, 401)}
    )
    def get(self, request):
        params = validate_query(NoteListQuerySerializer, request)
        return Response(NoteSerializer(note_services.list_notes(user=request.user, q=params.get("q")), many=True).data)

    @extend_schema(
        summary="Create a note (optional reminder date)",
        request=NoteCreateSerializer,
        responses={201: NoteSerializer, **errors(400, 401, s400=error_codes.NOTE_TITLE_REQUIRED)},
    )
    def post(self, request):
        ser = NoteCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        note = note_services.create_note(user=request.user, **ser.validated_data)
        return Response(NoteSerializer(note).data, status=201)


class NoteDetailView(APIView):
    @extend_schema(summary="Get a note", responses={200: NoteSerializer, **errors(401, 404, **_NOTE_404)})
    def get(self, request, note_id: int):
        return Response(NoteSerializer(note_services.get_note(user=request.user, note_id=note_id)).data)

    @extend_schema(
        summary="Edit a note",
        request=NoteUpdateSerializer,
        responses={200: NoteSerializer, **errors(400, 401, 404, **_NOTE_404)},
    )
    def patch(self, request, note_id: int):
        ser = NoteUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        note = note_services.update_note(user=request.user, note_id=note_id, **ser.validated_data)
        return Response(NoteSerializer(note).data)

    @extend_schema(summary="Delete a note", request=None, responses={204: None, **errors(401, 404, **_NOTE_404)})
    def delete(self, request, note_id: int):
        note_services.delete_note(user=request.user, note_id=note_id)
        return Response(status=204)
