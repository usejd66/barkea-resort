from django.apps import AppConfig


class ResortConfig(AppConfig):
    name = 'resort'

    def ready(self):
        from . import signals  # noqa: F401  (regjistron sinjalet e fotove)
