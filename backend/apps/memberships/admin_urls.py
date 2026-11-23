from rest_framework.routers import SimpleRouter

from .views import CollegeViewSet, MembershipRecordViewSet

router = SimpleRouter()
router.register("colleges", CollegeViewSet, basename="admin-college")
router.register("memberships", MembershipRecordViewSet, basename="admin-membership")
urlpatterns = router.urls
