from rest_framework.permissions import BasePermission


class DenyAll(BasePermission):
    """Default permission: a view that forgets to declare permissions is closed."""

    def has_permission(self, request, view):
        return False


class IsVerifiedUser(BasePermission):
    """An authenticated, active account whose institutional email is verified."""

    message = "A verified account is required."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.email_verified_at)


class IsAdministrator(IsVerifiedUser):
    """A verified account holding the platform Administrator role."""

    message = "Administrator role required."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.is_administrator


class HasActiveMembership(IsVerifiedUser):
    """A verified account linked to an ACTIVE administrator-managed membership record."""

    message = "An active university membership record is required."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        from apps.memberships.eligibility import get_verified_attributes

        return get_verified_attributes(request.user) is not None
