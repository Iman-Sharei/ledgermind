from rest_framework import status
from rest_framework.exceptions import APIException

from apps.utils import error_codes


class AppError(Exception):
    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        self.code = code or error_codes.API_ERROR


class CodedAPIException(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = error_codes.API_ERROR
    default_detail = "Request could not be processed."

    def __init__(self, detail=None, code=None):
        super().__init__(detail=detail, code=code)
        if code:
            self.default_code = code

    @property
    def code(self) -> str:
        """Stable machine code (mirrors AppError.code for uniform handling/tests)."""
        return self.default_code


class BusinessRuleViolationError(CodedAPIException):
    default_code = error_codes.BUSINESS_RULE_VIOLATION
    default_detail = "Business rule validation failed."


class UnauthorizedError(CodedAPIException):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = error_codes.UNAUTHORIZED
    default_detail = "Authentication credentials were not provided or are invalid."


class ForbiddenError(CodedAPIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = error_codes.FORBIDDEN
    default_detail = "You do not have permission to perform this action."


class ResourceNotFoundError(CodedAPIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = error_codes.NOT_FOUND
    default_detail = "Requested resource was not found."


class ConflictError(CodedAPIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = error_codes.CONFLICT
    default_detail = "Request conflicts with the current resource state."


class RateLimitError(CodedAPIException):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = error_codes.TOO_MANY_REQUESTS
    default_detail = "Too many requests. Try again later."


class ServiceUnavailableError(CodedAPIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = error_codes.SERVICE_UNAVAILABLE
    default_detail = "Service temporarily unavailable."
