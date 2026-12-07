"""CORS solo para probar la app Flutter en el navegador en local (``flutter run -d web-server``).

La app nativa (Android) no necesita CORS. La versión web se sirve en otro puerto
(p. ej. http://localhost:5000) y el navegador exige que la API del LIMS lo permita.

Solo actúa con ``DEBUG=True`` (se agrega en ``settings/dev.py``, nunca en prod), solo
sobre ``/api/v1/`` y solo para orígenes que cumplan ``API_CORS_ORIGENES_DEV``
(por defecto http://localhost:<puerto> y http://127.0.0.1:<puerto>). La API usa JWT en
la cabecera Authorization, no cookies, así que no se permiten credenciales.
"""
import re

from django.conf import settings
from django.http import HttpResponse

PREFIJO = '/api/v1/'
METODOS = 'GET, POST, PATCH, PUT, DELETE, OPTIONS'
CABECERAS = 'Authorization, Content-Type, Accept'
EXPUESTAS = 'Retry-After, Content-Disposition'


class CorsApiDevMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        patron = getattr(settings, 'API_CORS_ORIGENES_DEV', r'^http://(localhost|127\.0\.0\.1)(:\d+)?$')
        self.origenes = re.compile(patron)

    def _origen_permitido(self, request):
        if not settings.DEBUG or not request.path.startswith(PREFIJO):
            return None
        origen = request.headers.get('Origin')
        if origen and self.origenes.match(origen):
            return origen
        return None

    def __call__(self, request):
        origen = self._origen_permitido(request)
        if origen and request.method == 'OPTIONS' and 'Access-Control-Request-Method' in request.headers:
            # Preflight: se responde aquí, antes de la autenticación y los límites de DRF.
            respuesta = HttpResponse(status=204)
            respuesta['Access-Control-Allow-Methods'] = METODOS
            respuesta['Access-Control-Allow-Headers'] = CABECERAS
            respuesta['Access-Control-Max-Age'] = '600'
        else:
            respuesta = self.get_response(request)
        if origen:
            respuesta['Access-Control-Allow-Origin'] = origen
            respuesta['Access-Control-Expose-Headers'] = EXPUESTAS
            respuesta['Vary'] = ', '.join(filter(None, [respuesta.get('Vary'), 'Origin']))
        return respuesta
