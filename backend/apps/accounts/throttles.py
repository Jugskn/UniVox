import hashlib

from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle

from apps.common.resilient_cache import throttle_cache

from .emails import normalize_email


class IPScopedThrottle(ScopedRateThrottle):
    """Per-client-IP throttle; the scope comes from the view's ``throttle_scope``."""

    cache = throttle_cache


class LoginEmailThrottle(SimpleRateThrottle):
    """Throttle login attempts per target email, regardless of source IP."""

    scope = "login_email"
    cache = throttle_cache

    def get_cache_key(self, request, view):
        email = normalize_email(str(request.data.get("email", "")))
        if not email:
            return None
        ident = hashlib.sha256(email.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class UserScopedThrottle(ScopedRateThrottle):
    """Per-account throttle (signed-in callers); the scope comes from ``throttle_scope``.
    The key holds a hash of the account id, not the id itself."""

    cache = throttle_cache

    def get_cache_key(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return None
        ident = hashlib.sha256(f"user:{request.user.pk}".encode()).hexdigest()[:32]
        return self.cache_format % {"scope": self.scope, "ident": ident}
