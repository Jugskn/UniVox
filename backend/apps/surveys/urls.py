from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    CreatorCollegeListView,
    CreatorQuestionViewSet,
    CreatorSurveyViewSet,
    GenerateSurveyView,
    SurveyViewSet,
)

router = SimpleRouter()
router.register("surveys", SurveyViewSet, basename="survey")
router.register("creator/surveys", CreatorSurveyViewSet, basename="creator-survey")

questions = CreatorQuestionViewSet.as_view({"get": "list", "post": "create"})
question_detail = CreatorQuestionViewSet.as_view(
    {"get": "retrieve", "patch": "partial_update", "delete": "destroy"}
)
reorder = CreatorQuestionViewSet.as_view({"post": "reorder"})

urlpatterns = [
    # Before the router: "generate" must not be read as a survey id.
    path("creator/surveys/generate/", GenerateSurveyView.as_view(), name="creator-survey-generate"),
    *router.urls,
    path("creator/colleges/", CreatorCollegeListView.as_view(), name="creator-college-list"),
    path(
        "creator/surveys/<uuid:survey_pk>/questions/",
        questions,
        name="creator-question-list",
    ),
    path(
        "creator/surveys/<uuid:survey_pk>/questions/reorder/",
        reorder,
        name="creator-question-reorder",
    ),
    path(
        "creator/surveys/<uuid:survey_pk>/questions/<uuid:pk>/",
        question_detail,
        name="creator-question-detail",
    ),
]
