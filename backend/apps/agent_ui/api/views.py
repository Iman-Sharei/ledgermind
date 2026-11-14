from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView


class AgentStripView(APIView):
    """UI seam only — no LLM. Returns empty suggestion for now."""

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response(
            {
                "enabled": False,
                "provider": None,
                "suggestion": None,
                "popup_available": False,
            }
        )
