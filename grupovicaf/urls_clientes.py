"""URLconf del portal de clientes (SITE_ROLE=clientes): sin admin, sin rutas del LIMS (regla 4)."""
from django.urls import include, path

from portal_clientes.views import robots_txt

urlpatterns = [
    path('robots.txt', robots_txt, name='robots_txt'),
    path('', include('portal_clientes.urls')),
]
