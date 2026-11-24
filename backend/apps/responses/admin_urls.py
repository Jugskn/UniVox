from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register(
    "text-moderation", views.AdminTextModerationViewSet, basename="admin-text-moderation"
)
router.register(
    "maintenance-runs", views.AdminMaintenanceRunViewSet, basename="admin-maintenance-run"
)

urlpatterns = [
    *router.urls,
    path(
        "surveys/<uuid:survey_id>/results/",
        views.AdminResultsView.as_view(),
        name="admin-survey-results",
    ),
    path(
        "surveys/<uuid:survey_id>/participation/",
        views.AdminParticipationView.as_view(),
        name="admin-survey-participation",
    ),
    path(
        "participation-stats/",
        views.AdminParticipationStatsView.as_view(),
        name="admin-participation-stats",
    ),
    path(
        "submission-attempts/",
        views.AdminSubmissionAttemptsView.as_view(),
        name="admin-submission-attempts",
    ),
]
