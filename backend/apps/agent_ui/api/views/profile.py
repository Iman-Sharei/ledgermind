from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.agent_ui.api.serializers import (
    AgentProfileOutputSerializer,
    AgentQueuedSerializer,
    AgentReindexOutputSerializer,
    AsyncQuerySerializer,
)
from apps.agent_ui.services import advisor as advisor_services
from apps.agent_ui.services.memory import reindex_user_memory
from apps.agent_ui.services.profile_builder import build_spend_profile
from apps.agent_ui.tasks import rebuild_spend_profile, reindex_agent_memory
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors


class AgentProfileView(APIView):
    @extend_schema(summary="Spend-style learning profile status", responses={200: AgentProfileOutputSerializer, **errors(401)})
    def get(self, request):
        return Response(advisor_services.profile_status(user=request.user))


class AgentProfileRebuildView(APIView):
    @extend_schema(
        summary="Rebuild the spend profile now (or queue with ?async=1)",
        parameters=[AsyncQuerySerializer],
        request=None,
        responses={200: AgentProfileOutputSerializer, 202: AgentQueuedSerializer, **errors(400, 401)},
    )
    def post(self, request):
        if validate_query(AsyncQuerySerializer, request)["async"]:
            rebuild_spend_profile.delay(request.user.id)
            return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)
        build_spend_profile(user=request.user)
        advisor_services.invalidate_strip(request.user.id)
        return Response(advisor_services.profile_status(user=request.user))


class AgentMemoryReindexView(APIView):
    @extend_schema(
        summary="Reindex personal note/title memory (or queue with ?async=1)",
        parameters=[AsyncQuerySerializer],
        request=None,
        responses={200: AgentReindexOutputSerializer, 202: AgentQueuedSerializer, **errors(400, 401)},
    )
    def post(self, request):
        if validate_query(AsyncQuerySerializer, request)["async"]:
            reindex_agent_memory.delay(request.user.id)
            return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)
        return Response({"indexed": reindex_user_memory(user=request.user)})
