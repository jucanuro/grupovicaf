from django.contrib import admin
from django.urls import path, include, re_path
from django.views.generic import RedirectView

from django.conf import settings
from django.conf.urls.static import static

from correo import views as correo_views
from core.views_media import media as media_protegida

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('inicio/', correo_views.inicio, name='inicio'),
    path('correo/', include('correo.urls_lab', namespace='correo')),
    path('capacitaciones/', include('capacitaciones.urls_lab', namespace='capacitaciones')),
    # Accesos del portal de clientes (aprobar, invitar, revocar): antes que clientes/ para que no lo capture.
    path('clientes/portal/', include('portal_clientes.urls_lab', namespace='portal_lab')),
    path('clientes/', include('clientes.urls', namespace='clientes')),
    # Personal es un módulo propio (HU-LIMS-59): /personal/. Las direcciones viejas redirigen con 301.
    path('personal/', include('trabajadores.urls', namespace='trabajadores')),
    re_path(r'^trabajadores/(?P<resto>.*)$', RedirectView.as_view(url='/personal/%(resto)s', permanent=True, query_string=True)),
    path('servicios/', include('servicios.urls', namespace='servicios')),
    path('proyectos/', include('proyectos.urls',namespace='proyectos')),
    path('actividades/', include('actividades.urls',namespace='actividades')),
    path('analisis/', include('analisis.urls', namespace='analisis')),
    # API REST para la app móvil (Flutter). Solo en el LIMS, nunca en la web pública.
    path('api/v1/', include('api.urls', namespace='api')),
]
# Media protegida (core/views_media.py): solo con sesión, salvo correo/firmas/ (la cargan los clientes de correo).
urlpatterns += [re_path(rf'^{settings.MEDIA_URL.lstrip("/")}(?P<ruta>.+)$', media_protegida, name='media')]
