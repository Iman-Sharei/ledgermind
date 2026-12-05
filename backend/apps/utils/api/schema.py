"""Shared OpenAPI error responses so every endpoint documents its failure modes."""

from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers

from apps.utils import error_codes


class APIErrorResponseSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    errors = serializers.JSONField(required=False)


def err(description: str) -> OpenApiResponse:
    return OpenApiResponse(response=APIErrorResponseSerializer, description=description)


def errors(*statuses: int, **descriptions: str) -> dict:
    """`errors(400, 401, 404, s404="cheque_not_found")` → responses dict fragment."""
    defaults = {
        400: error_codes.VALIDATION_ERROR,
        401: error_codes.NOT_AUTHENTICATED,
        403: error_codes.FORBIDDEN,
        404: error_codes.NOT_FOUND,
        409: error_codes.CONFLICT,
        429: error_codes.TOO_MANY_REQUESTS,
        503: error_codes.SERVICE_UNAVAILABLE,
    }
    return {s: err(descriptions.get(f"s{s}", defaults[s])) for s in statuses}
