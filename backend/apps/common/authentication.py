from rest_framework.authentication import SessionAuthentication


class CsrfEnforcedSessionAuthentication(SessionAuthentication):
    """Session authentication that enforces CSRF on every unsafe request (D-021).

    DRF's stock class checks CSRF only for already-authenticated users, which leaves
    anonymous endpoints such as login and OTP verification open to login CSRF.
    Safe methods (GET, HEAD, OPTIONS) pass the CSRF check unchanged.
    """

    def authenticate(self, request):
        self.enforce_csrf(request)
        user = getattr(request._request, "user", None)
        if not user or not user.is_active:
            return None
        return (user, None)

    def authenticate_header(self, request):
        # A WWW-Authenticate value makes DRF answer 401 (not 403) when unauthenticated.
        return 'Session realm="api"'
