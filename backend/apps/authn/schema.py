from drf_spectacular.extensions import OpenApiAuthenticationExtension


class DeviceSessionJWTScheme(OpenApiAuthenticationExtension):
    target_class = "apps.authn.authentication.DeviceSessionJWTAuthentication"
    name = "DeviceSessionJWT"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": "Access token from /api/auth/login|register|refresh (15 min, bound to a device session).",
        }
