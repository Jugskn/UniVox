import hashlib

from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle

from .emails import normalize_email


class IPScopedThrottle(ScopedRateThrottle):
    """Per-client-IP throttle; the scope comes from the view's ``throttle_scope``."""


class LoginEmailThrottle(SimpleRateThrottle):
    """Throttle login attempts per target email, regardless of source IP."""

    scope = "login_email"

    def get_cache_key(self, request, view):
        email = normalize_email(str(request.data.get("email", "")))
        if not email:
            return None
        ident = hashlib.sha256(email.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}
