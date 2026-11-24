from django.urls import path

from .consumers import SurveyResultsConsumer

websocket_urlpatterns = [
    path(
        "ws/v1/surveys/<uuid:survey_id>/results/",
        SurveyResultsConsumer.as_asgi(),
        name="ws-survey-results",
    ),
]
