from django.urls import path

from . import views

urlpatterns = [
    path(
        "surveys/<uuid:survey_id>/participation/",
        views.ParticipationView.as_view(),
        name="survey-participation",
    ),
    path(
        "surveys/<uuid:survey_id>/response/", views.ResponseView.as_view(), name="survey-response"
    ),
    path(
        "surveys/<uuid:survey_id>/response/withdraw/",
        views.WithdrawView.as_view(),
        name="survey-response-withdraw",
    ),
    path("surveys/<uuid:survey_id>/results/", views.ResultsView.as_view(), name="survey-results"),
    path(
        "surveys/<uuid:survey_id>/text-responses/",
        views.PublicTextView.as_view(),
        name="survey-text-responses",
    ),
    path(
        "creator/surveys/<uuid:survey_id>/results/",
        views.CreatorResultsView.as_view(),
        name="creator-survey-results",
    ),
    path(
        "creator/surveys/<uuid:survey_id>/text-responses/",
        views.CreatorTextView.as_view(),
        name="creator-survey-text-responses",
    ),
]
