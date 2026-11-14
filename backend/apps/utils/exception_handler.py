from rest_framework.views import exception_handler

from apps.utils.exceptions import AppError, CodedAPIException
from apps.utils import error_codes


def coded_exception_handler(exc, context):
    if isinstance(exc, AppError):
        from rest_framework.response import Response

        return Response(
            {"code": exc.code or error_codes.API_ERROR, "message": str(exc)},
            status=400,
        )

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, CodedAPIException):
        response.data = {
            "code": getattr(exc, "default_code", error_codes.API_ERROR),
            "message": str(exc.detail),
        }
    elif isinstance(response.data, dict) and "detail" in response.data:
        response.data = {
            "code": error_codes.API_ERROR,
            "message": str(response.data["detail"]),
        }
    elif isinstance(response.data, dict):
        response.data = {
            "code": error_codes.VALIDATION_ERROR,
            "message": "Validation failed.",
            "errors": response.data,
        }
    return response
