from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authn.api.serializers import (
    LoginSerializer,
    RefreshSerializer,
    RegisterSerializer,
    TokenPairSerializer,
)
from apps.authn.services import auth as auth_services


class RegisterView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=RegisterSerializer, responses=TokenPairSerializer)
    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = auth_services.register_user(
            email=ser.validated_data["email"],
            password=ser.validated_data["password"],
            display_name=ser.validated_data.get("display_name", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        return Response(TokenPairSerializer(result).data, status=201)


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=LoginSerializer, responses=TokenPairSerializer)
    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = auth_services.login_user(
            email=ser.validated_data["email"],
            password=ser.validated_data["password"],
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        return Response(TokenPairSerializer(result).data)


class RefreshView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(request=RefreshSerializer, responses=TokenPairSerializer)
    def post(self, request):
        ser = RefreshSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = auth_services.refresh_session(refresh_token=ser.validated_data["refresh"])
        return Response(TokenPairSerializer(result).data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={204: None})
    def post(self, request):
        session = getattr(request, "device_session", None)
        if session:
            auth_services.logout_session(session=session)
        return Response(status=204)
