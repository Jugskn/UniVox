from rest_framework.permissions import BasePermission

from .models import OrganizationRepresentative


def is_active_creator(user, organization) -> bool:
    return (
        OrganizationRepresentative.objects.active_creators()
        .filter(user=user, organization=organization)
        .exists()
    )


class IsCreatorOfOrganizationOrAdmin(BasePermission):
    """Object-level: an active creator of *this* organization, or an Administrator.

    Phase 2 reuses this for survey management scoped to an organization.
    """

    message = "Creator access for this organization is required."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.email_verified_at)

    def has_object_permission(self, request, view, obj):
        if request.user.is_administrator:
            return True
        return is_active_creator(request.user, obj)
