from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class CsrfEnforcedSessionScheme(OpenApiAuthenticationExtension):
    target_class = "apps.common.authentication.CsrfEnforcedSessionAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": settings.SESSION_COOKIE_NAME,
            "description": (
                "Django session cookie (D-021). Unsafe methods also require the X-CSRFToken "
                "header with the value of the csrftoken cookie (GET /api/v1/auth/csrf)."
            ),
        }
