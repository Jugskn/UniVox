from rest_framework.routers import SimpleRouter

from .views import AccreditationRequestViewSet, OrganizationViewSet

router = SimpleRouter()
router.register("organizations", OrganizationViewSet, basename="organization")
router.register(
    "accreditation-requests", AccreditationRequestViewSet, basename="accreditation-request"
)
urlpatterns = router.urls
