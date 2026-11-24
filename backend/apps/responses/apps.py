from django.apps import AppConfig


class ResponsesConfig(AppConfig):
    name = "apps.responses"
    label = "responses"

    def ready(self):
        from . import receivers  # noqa: F401  (lifecycle and account-withdrawal hooks)
