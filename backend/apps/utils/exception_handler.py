from django.utils.cache import patch_vary_headers
from rest_framework import status as http_status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.utils import error_codes
from apps.utils.error_messages import locale_from_accept_language, localized, normalize_locale
from apps.utils.exceptions import AppError, CodedAPIException

# Fallback codes for DRF/Django exceptions that carry no project code.
_STATUS_CODES = {
    http_status.HTTP_401_UNAUTHORIZED: error_codes.NOT_AUTHENTICATED,
    http_status.HTTP_403_FORBIDDEN: error_codes.FORBIDDEN,
    http_status.HTTP_404_NOT_FOUND: error_codes.NOT_FOUND,
    http_status.HTTP_405_METHOD_NOT_ALLOWED: error_codes.METHOD_NOT_ALLOWED,
    http_status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: error_codes.UNSUPPORTED_MEDIA_TYPE,
    http_status.HTTP_429_TOO_MANY_REQUESTS: error_codes.TOO_MANY_REQUESTS,
}


def _locale(context) -> str | None:
    """The signed-in user's locale, else Accept-Language (never re-runs authentication)."""
    request = (context or {}).get("request")
    if request is None:
        return None
    user = getattr(request, "_user", None)  # set only once DRF authenticated the request
    if getattr(user, "is_authenticated", False) and (loc := normalize_locale(getattr(user, "locale", None))):
        return loc
    return locale_from_accept_language(request.META.get("HTTP_ACCEPT_LANGUAGE"))


def _localize(response: Response, context) -> Response:
    """`message` in the caller's language; the service's English sentence stays in `detail`."""
    data = response.data
    text = localized(data.get("code", ""), _locale(context)) if isinstance(data, dict) else None
    if text:
        data["detail"] = data.get("message", "")
        data["message"] = text
    patch_vary_headers(response, ("Accept-Language",))
    return response


def coded_exception_handler(exc, context):
    """Every error body is `{code, message[, errors][, detail]}` with a stable machine code."""
    if isinstance(exc, AppError):
        return _localize(
            Response({"code": exc.code or error_codes.API_ERROR, "message": str(exc)}, status=http_status.HTTP_400_BAD_REQUEST),
            context,
        )

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, CodedAPIException):
        response.data = {"code": exc.code, "message": str(exc.detail)}
        return _localize(response, context)

    data = response.data
    if isinstance(data, dict) and set(data.keys()) <= {"detail"}:
        code = _STATUS_CODES.get(response.status_code, error_codes.API_ERROR)
        if response.status_code == http_status.HTTP_400_BAD_REQUEST:
            code = error_codes.PARSE_ERROR
        response.data = {"code": code, "message": str(data.get("detail", ""))}
    elif isinstance(data, (dict, list)):
        response.data = {
            "code": error_codes.VALIDATION_ERROR,
            "message": "Validation failed.",
            "errors": data,
        }
    return _localize(response, context)
