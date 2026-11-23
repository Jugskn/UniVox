from rest_framework.routers import SimpleRouter

from .views import AdminSurveyRemovalViewSet, AdminSurveyViewSet

router = SimpleRouter()
router.register("surveys", AdminSurveyViewSet, basename="admin-survey")
router.register("survey-removals", AdminSurveyRemovalViewSet, basename="admin-survey-removal")
urlpatterns = router.urls
