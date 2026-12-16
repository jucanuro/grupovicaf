"""URLconf del portal de clientes (SITE_ROLE=clientes): sin admin, sin rutas del LIMS (regla 4)."""
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from portal_clientes.views import robots_txt

urlpatterns = [
    path('robots.txt', robots_txt, name='robots_txt'),
    path('favicon.ico', RedirectView.as_view(url=static('img/icono/favicon.ico'), permanent=False)),
    path('', include('portal_clientes.urls')),
]
