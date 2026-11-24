from django.apps import AppConfig


class CommonConfig(AppConfig):
    name = "apps.common"
    label = "common"

    def ready(self):
        from . import checks, schema  # noqa: F401  (deploy checks, OpenAPI auth extension)
