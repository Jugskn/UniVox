from django.apps import AppConfig


class SurveysConfig(AppConfig):
    name = "apps.surveys"
    label = "surveys"

    def ready(self):
        from . import checks  # noqa: F401  (registers the deploy check)
