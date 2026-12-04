from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = 'API de la app móvil'

    def ready(self):
        from . import signals  # noqa: F401  (conecta el aviso push)
