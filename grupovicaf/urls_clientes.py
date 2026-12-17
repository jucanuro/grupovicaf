"""URLconf del portal de clientes (SITE_ROLE=clientes): sin admin, sin rutas del LIMS (regla 4)."""
from django.templatetags.static import static
from django.urls import include, path
from django.shortcuts import redirect

from portal_clientes.views import robots_txt

def favicon(request):
    # static() al pedirse (no al importar): con el manifiesto de producción, importar antes de collectstatic fallaba.
    return redirect(static('img/icono/favicon.ico'))


urlpatterns = [
    path('robots.txt', robots_txt, name='robots_txt'),
    path('favicon.ico', favicon, name='favicon'),
    path('', include('portal_clientes.urls')),
]
