from rest_framework.routers import SimpleRouter

from .views import (
    AdminAccreditationRequestViewSet,
    AdminOrganizationViewSet,
    AdminRepresentativeViewSet,
)

router = SimpleRouter()
router.register(
    "accreditation-requests",
    AdminAccreditationRequestViewSet,
    basename="admin-accreditation-request",
)
router.register("organizations", AdminOrganizationViewSet, basename="admin-organization")
router.register("representatives", AdminRepresentativeViewSet, basename="admin-representative")
urlpatterns = router.urls
