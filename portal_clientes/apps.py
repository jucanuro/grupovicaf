from django.apps import AppConfig


class PortalClientesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'portal_clientes'
    verbose_name = 'Portal de clientes'

    def ready(self):
        from .signals import conectar
        conectar()
